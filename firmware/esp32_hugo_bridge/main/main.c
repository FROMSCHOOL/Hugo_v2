/*
 * Hugo ESP32 Central Bridge (ESP-IDF main.c)
 *
 * Responsibilities:
 *  1. Connects via Wi-Fi to Hugo Laptop Central Brain webserver (:8000)
 *  2. Polls GET /api/status -> updates 12V Eye Light Relay (GPIO27) & forwards
 *     arm commands ("ARM:<POSE>\n") over UART2 (GPIO17 TX / GPIO16 RX) to the
 *     separate Arm Arduino.
 *  3. Reads chest-mounted sensors:
 *       - ECG (AD8232) on ADC1_CH4 (GPIO32) + LO+ (GPIO25) / LO- (GPIO26)
 *       - EMG (Muscle) on ADC1_CH5 (GPIO33)
 *       - MQ-135 (VOC) on ADC1_CH6 (GPIO34)
 *     and posts readings via POST /api/event ("SENSOR_TICK").
 */

#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/event_groups.h"
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_log.h"
#include "nvs_flash.h"
#include "esp_http_client.h"
#include "driver/uart.h"
#include "driver/gpio.h"
#include "esp_adc/adc_oneshot.h"
#include "cJSON.h"

// ---------------- CONFIGURATION ----------------
#define WIFI_SSID        "YOUR_WIFI_SSID"
#define WIFI_PASS        "YOUR_WIFI_PASSWORD"
#define HUGO_SERVER_BASE "http://192.168.1.100:8000"

// UART2 -> Separate Arm Arduino (via 3.3V<->5V voltage divider/shifter)
#define ARM_UART_NUM     UART_NUM_2
#define ARM_UART_TX_PIN  GPIO_NUM_17
#define ARM_UART_RX_PIN  GPIO_NUM_16
#define ARM_UART_BAUD    115200

// 12V Eye Light Relay
#define EYE_RELAY_PIN    GPIO_NUM_27

// Chest Sensors (ADC1 channels - safe alongside Wi-Fi!)
#define ECG_ADC_CH       ADC_CHANNEL_4  // GPIO32
#define EMG_ADC_CH       ADC_CHANNEL_5  // GPIO33
#define MQ135_ADC_CH     ADC_CHANNEL_6  // GPIO34
#define ECG_LO_PLUS_PIN  GPIO_NUM_25
#define ECG_LO_MINUS_PIN GPIO_NUM_26

static const char *TAG = "HUGO_ESP32";
static EventGroupHandle_t s_wifi_ev;
static const int WIFI_CONNECTED_BIT = BIT0;
static adc_oneshot_unit_handle_t s_adc1;
static char s_last_pose[32] = "";
static char s_last_drive[48] = "";
static float s_us_left_cm = 120.0f;
static float s_us_right_cm = 120.0f;
static char s_http_buf[2048];
static int  s_http_len = 0;

static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data) {
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(s_wifi_ev, WIFI_CONNECTED_BIT);
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        xEventGroupSetBits(s_wifi_ev, WIFI_CONNECTED_BIT);
        ESP_LOGI(TAG, "Wi-Fi connected.");
    }
}

static void wifi_init(void) {
    s_wifi_ev = xEventGroupCreate();
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &wifi_event_handler, NULL));

    wifi_config_t wifi_cfg = {
        .sta = {
            .ssid = WIFI_SSID,
            .password = WIFI_PASS,
        },
    };
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi_cfg));
    ESP_ERROR_CHECK(esp_wifi_start());
}

static void hardware_init(void) {
    // UART2 for Arm Arduino
    uart_config_t uart_cfg = {
        .baud_rate = ARM_UART_BAUD,
        .data_bits = UART_DATA_8_BITS,
        .parity    = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_driver_install(ARM_UART_NUM, 1024, 1024, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(ARM_UART_NUM, &uart_cfg));
    ESP_ERROR_CHECK(uart_set_pin(ARM_UART_NUM, ARM_UART_TX_PIN, ARM_UART_RX_PIN, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));

    // 12V Eye Light Relay
    gpio_reset_pin(EYE_RELAY_PIN);
    gpio_set_direction(EYE_RELAY_PIN, GPIO_MODE_OUTPUT);
    gpio_set_level(EYE_RELAY_PIN, 0);

    // AD8232 Leads-Off pins
    gpio_reset_pin(ECG_LO_PLUS_PIN);
    gpio_set_direction(ECG_LO_PLUS_PIN, GPIO_MODE_INPUT);
    gpio_reset_pin(ECG_LO_MINUS_PIN);
    gpio_set_direction(ECG_LO_MINUS_PIN, GPIO_MODE_INPUT);

    // ADC1 for ECG, EMG, MQ-135
    adc_oneshot_unit_init_cfg_t adc_cfg = { .unit_id = ADC_UNIT_1 };
    ESP_ERROR_CHECK(adc_oneshot_new_unit(&adc_cfg, &s_adc1));
    adc_oneshot_chan_cfg_t ch_cfg = { .bitwidth = ADC_BITWIDTH_DEFAULT, .atten = ADC_ATTEN_DB_12 };
    ESP_ERROR_CHECK(adc_oneshot_config_channel(s_adc1, ECG_ADC_CH, &ch_cfg));
    ESP_ERROR_CHECK(adc_oneshot_config_channel(s_adc1, EMG_ADC_CH, &ch_cfg));
    ESP_ERROR_CHECK(adc_oneshot_config_channel(s_adc1, MQ135_ADC_CH, &ch_cfg));
}

static esp_err_t http_ev_handler(esp_http_client_event_t *evt) {
    if (evt->event_id == HTTP_EVENT_ON_DATA && evt->data_len > 0) {
        int copy_len = evt->data_len;
        if (s_http_len + copy_len >= (int)sizeof(s_http_buf) - 1) {
            copy_len = (int)sizeof(s_http_buf) - 1 - s_http_len;
        }
        if (copy_len > 0) {
            memcpy(s_http_buf + s_http_len, evt->data, copy_len);
            s_http_len += copy_len;
            s_http_buf[s_http_len] = '\0';
        }
    }
    return ESP_OK;
}

static void send_arm_uart(const char *cmd) {
    uart_write_bytes(ARM_UART_NUM, cmd, strlen(cmd));
    uart_write_bytes(ARM_UART_NUM, "\n", 1);
    ESP_LOGI(TAG, "UART -> Arm Arduino: %s", cmd);
}

static void poll_server_and_act(void) {
    char url[128];
    snprintf(url, sizeof(url), "%s/api/status", HUGO_SERVER_BASE);
    s_http_len = 0;
    s_http_buf[0] = '\0';

    esp_http_client_config_t cfg = {
        .url = url,
        .timeout_ms = 2500,
        .event_handler = http_ev_handler,
    };
    esp_http_client_handle_t client = esp_http_client_init(&cfg);
    if (esp_http_client_perform(client) == ESP_OK && esp_http_client_get_status_code(client) == 200) {
        cJSON *root = cJSON_Parse(s_http_buf);
        if (root) {
            cJSON *ui = cJSON_GetObjectItem(root, "ui_status");
            const char *ui_str = cJSON_IsString(ui) ? ui->valuestring : "IDLE";

            // 12V Eye Light Relay: ON when active, OFF when IDLE
            int eye_on = (strcmp(ui_str, "IDLE") != 0) ? 1 : 0;
            gpio_set_level(EYE_RELAY_PIN, eye_on);

            // Forward arm pose to separate Arduino over UART2
            cJSON *telem = cJSON_GetObjectItem(root, "telemetry");
            cJSON *pose  = telem ? cJSON_GetObjectItem(telem, "arm_pose") : NULL;
            const char *pose_str = cJSON_IsString(pose) ? pose->valuestring : "REST";
            if (strcmp(pose_str, s_last_pose) != 0) {
                snprintf(s_last_pose, sizeof(s_last_pose), "%s", pose_str);
                char cmd[48];
                snprintf(cmd, sizeof(cmd), "ARM:%s", pose_str);
                send_arm_uart(cmd);
            }

            // Forward base drive command (Manual / Obstacle Avoid / Follow-Me)
            cJSON *drive = telem ? cJSON_GetObjectItem(telem, "drive") : NULL;
            if (drive) {
                cJSON *dcmd = cJSON_GetObjectItem(drive, "cmd");
                cJSON *dspd = cJSON_GetObjectItem(drive, "speed");
                const char *dcmd_str = cJSON_IsString(dcmd) ? dcmd->valuestring : "STOP";
                int spd = cJSON_IsNumber(dspd) ? dspd->valueint : 0;
                char drv_line[48];
                snprintf(drv_line, sizeof(drv_line), "DRV:%s:%d", dcmd_str, spd);
                if (strcmp(drv_line, s_last_drive) != 0) {
                    snprintf(s_last_drive, sizeof(s_last_drive), "%s", drv_line);
                    send_arm_uart(drv_line);
                }
            }
            cJSON_Delete(root);
        }
    }
    esp_http_client_cleanup(client);
}

static void post_chest_sensors(void) {
    int ecg_raw = 0, emg_raw = 0, mq135_raw = 0;
    int leads_off = gpio_get_level(ECG_LO_PLUS_PIN) || gpio_get_level(ECG_LO_MINUS_PIN);

    if (!leads_off) {
        adc_oneshot_read(s_adc1, ECG_ADC_CH, &ecg_raw);
    }
    adc_oneshot_read(s_adc1, EMG_ADC_CH, &emg_raw);
    adc_oneshot_read(s_adc1, MQ135_ADC_CH, &mq135_raw);

    cJSON *body = cJSON_CreateObject();
    cJSON_AddStringToObject(body, "event_type", "SENSOR_TICK");
    cJSON_AddStringToObject(body, "source", "esp32_chest");
    cJSON *payload = cJSON_AddObjectToObject(body, "payload");
    cJSON_AddNumberToObject(payload, "ecg_raw", ecg_raw);
    cJSON_AddBoolToObject(payload, "ecg_leads_off", leads_off);
    cJSON_AddNumberToObject(payload, "emg_raw", emg_raw);
    cJSON_AddNumberToObject(payload, "mq135_raw", mq135_raw);
    cJSON_AddNumberToObject(payload, "left_cm", s_us_left_cm);
    cJSON_AddNumberToObject(payload, "right_cm", s_us_right_cm);

    char *json_str = cJSON_PrintUnformatted(body);
    cJSON_Delete(body);

    char url[128];
    snprintf(url, sizeof(url), "%s/api/event", HUGO_SERVER_BASE);
    esp_http_client_config_t cfg = {
        .url = url,
        .method = HTTP_METHOD_POST,
        .timeout_ms = 2500,
    };
    esp_http_client_handle_t client = esp_http_client_init(&cfg);
    esp_http_client_set_header(client, "Content-Type", "application/json");
    esp_http_client_set_post_field(client, json_str, strlen(json_str));
    esp_http_client_perform(client);
    esp_http_client_cleanup(client);
    free(json_str);
}

static void hugo_bridge_task(void *arg) {
    xEventGroupWaitBits(s_wifi_ev, WIFI_CONNECTED_BIT, pdFALSE, pdTRUE, portMAX_DELAY);
    int tick = 0;
    while (1) {
        poll_server_and_act();
        if (tick % 4 == 0) { // Post chest sensors every ~2 seconds
            post_chest_sensors();
        }
        // Drain any ACK or US:L:<cm>,R:<cm> lines from Arduino
        uint8_t rx[128];
        int len = uart_read_bytes(ARM_UART_NUM, rx, sizeof(rx) - 1, pdMS_TO_TICKS(50));
        if (len > 0) {
            rx[len] = '\0';
            float l = 0, r = 0;
            if (sscanf((char *)rx, "US:L:%f,R:%f", &l, &r) == 2) {
                s_us_left_cm = l;
                s_us_right_cm = r;
            }
            ESP_LOGI(TAG, "Arduino RX: %s", (char *)rx);
        }
        tick++;
        vTaskDelay(pdMS_TO_TICKS(500));
    }
}

void app_main(void) {
    ESP_ERROR_CHECK(nvs_flash_init());
    hardware_init();
    wifi_init();
    xTaskCreate(hugo_bridge_task, "hugo_bridge", 8192, NULL, 5, NULL);
}
