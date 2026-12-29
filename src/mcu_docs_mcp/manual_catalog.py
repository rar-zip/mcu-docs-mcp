"""Curated mainstream MCU/peripheral manual catalog, starter pack, and PDF URL importer.

Provides:
- A searchable directory of official reference manuals, datasheets, and errata across
  STM32, GigaDevice GD32, WCH CH32V, Espressif ESP32, Raspberry Pi RP2040/RP2350,
  NXP, TI, Nordic, domestic MCUs (APM32/N32/HC32), and common sensors/drivers.
- Official vendor search portals (ST, ST Chinese Community, LCSC/立创, AllDatasheet, etc.).
- Safe direct-PDF URL downloader with size cap and `%PDF-` magic-header validation.
- Built-in lightweight starter manuals (`RM0440` STM32G4 + `RM0090` STM32F407 ZH + `ES0182`)
  so first-time users can immediately experience highlighted PDF reading out of the box.
"""

from __future__ import annotations

import ipaddress
import re
import shutil
import socket
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

MAX_PDF_DOWNLOAD_BYTES = 80 * 1024 * 1024  # 80 MB safety cap
STARTER_DIR = Path(__file__).resolve().parent / "static" / "starter_manuals"


VENDOR_PORTALS: list[dict[str, str]] = [
    {
        "id": "st-mcu-cn",
        "vendor": "STMicroelectronics CN",
        "name_zh": "意法半导体中文官网（STM32 中文参考手册）",
        "name_en": "STMicroelectronics China (Chinese Reference Manuals)",
        "url": "https://www.stmcu.com.cn/Search?keyword=RM0090",
        "search_template": "https://www.stmcu.com.cn/Search?keyword={query}",
    },
    {
        "id": "lcsc",
        "vendor": "立创商城 LCSC",
        "name_zh": "立创商城免费数据手册检索（免登录查芯片/传感器 PDF）",
        "name_en": "LCSC Datasheet Search (MCUs & Sensors PDF)",
        "url": "https://so.szlcsc.com/",
        "search_template": "https://so.szlcsc.com/global.html?k={query}",
    },
    {
        "id": "gd32",
        "vendor": "GigaDevice 兆易创新",
        "name_zh": "兆易创新 GD32 官方资料与用户手册下载",
        "name_en": "GigaDevice GD32 Official Manuals & Datasheets",
        "url": "https://www.gigadevice.com.cn/technical-resource/mcu-resource-center",
        "search_template": "https://www.gigadevice.com.cn/zh-hans/search?keyword={query}",
    },
    {
        "id": "wch",
        "vendor": "WCH 沁恒微电子",
        "name_zh": "沁恒 CH32V / RISC-V 官方参考手册下载",
        "name_en": "WCH CH32V / RISC-V Official Reference Manuals",
        "url": "https://www.wch.cn/downloads/category/67.html",
        "search_template": "https://www.wch.cn/search?q={query}&t=downloads",
    },
    {
        "id": "espressif",
        "vendor": "Espressif 乐鑫",
        "name_zh": "乐鑫 ESP32 全系技术参考手册（中/英 PDF 直链）",
        "name_en": "Espressif ESP32 Technical Reference Manuals (Direct PDF)",
        "url": "https://documentation.espressif.com/zh/documentList?eol=false",
        "search_template": "https://documentation.espressif.com/zh/documentList?eol=false",
    },
    {
        "id": "alldatasheet",
        "vendor": "AllDatasheet",
        "name_zh": "AllDatasheet 全球芯片与传感器 PDF 检索",
        "name_en": "AllDatasheet Global IC & Sensor PDF Search",
        "url": "https://www.alldatasheet.com/",
        "search_template": "https://www.alldatasheet.com/view.jsp?Searchword={query}",
    },
]


MANUAL_CATALOG: list[dict[str, Any]] = [
    # --- STMicroelectronics STM32 ---
    {
        "id": "RM0440",
        "vendor": "ST",
        "family": "STM32G4",
        "chips": ["STM32G431", "STM32G474", "STM32G491", "STM32G4"],
        "title_zh": "STM32G4 系列参考手册（170MHz / TIMx_BDTR / HRTIM / FDCAN）",
        "title_en": "STM32G4 Series Reference Manual (170MHz / TIMx_BDTR / HRTIM / FDCAN)",
        "doc_type": "Reference Manual",
        "lang": "EN",
        "official_url": "https://www.st.com/resource/en/reference_manual/rm0440-stm32g4-series-advanced-armbased-32bit-mcus-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=RM0440",
        "direct_import": False,
        "starter_included": True,
        "tags": ["stm32", "g4", "g474", "g431", "rm0440", "170mhz", "bdtr", "hrtim", "fdcan", "motor"],
    },
    {
        "id": "RM0090",
        "vendor": "ST",
        "family": "STM32F4",
        "chips": ["STM32F405", "STM32F407", "STM32F429", "STM32F4"],
        "title_zh": "STM32F405/407/429 参考手册（168MHz / TIM1 / bxCAN / DMA）",
        "title_en": "STM32F405/407/429 Reference Manual (168MHz / TIM1 / bxCAN / DMA)",
        "doc_type": "Reference Manual",
        "lang": "EN/ZH",
        "official_url": "https://www.st.com/resource/en/reference_manual/rm0090-stm32f405415-stm32f407417-stm32f427437-and-stm32f429439-advanced-armbased-32bit-mcus-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=RM0090",
        "direct_import": False,
        "starter_included": True,
        "tags": ["stm32", "f4", "f407", "f405", "f429", "rm0090", "168mhz", "bdtr", "can"],
    },
    {
        "id": "RM0008",
        "vendor": "ST",
        "family": "STM32F1",
        "chips": ["STM32F103", "STM32F103C8T6", "STM32F103ZET6", "STM32F1"],
        "title_zh": "STM32F101/102/103/105/107 经典参考手册（72MHz）",
        "title_en": "STM32F101/102/103/105/107 Reference Manual (72MHz)",
        "doc_type": "Reference Manual",
        "lang": "EN/ZH",
        "official_url": "https://www.st.com/resource/en/reference_manual/rm0008-stm32f101xx-stm32f102xx-stm32f103xx-stm32f105xx-and-stm32f107xx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=RM0008",
        "direct_import": False,
        "starter_included": False,
        "tags": ["stm32", "f1", "f103", "f103c8t6", "rm0008", "72mhz"],
    },
    {
        "id": "RM0433",
        "vendor": "ST",
        "family": "STM32H7",
        "chips": ["STM32H743", "STM32H750", "STM32H742", "STM32H7"],
        "title_zh": "STM32H742/743/753/750 参考手册（480MHz / FDCAN / MDMA）",
        "title_en": "STM32H742/743/753/750 Reference Manual (480MHz / FDCAN / MDMA)",
        "doc_type": "Reference Manual",
        "lang": "EN",
        "official_url": "https://www.st.com/resource/en/reference_manual/rm0433-stm32h742-stm32h743753-and-stm32h750-value-line-advanced-armbased-32bit-mcus-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=RM0433",
        "direct_import": False,
        "starter_included": False,
        "tags": ["stm32", "h7", "h743", "h750", "rm0433", "480mhz", "fdcan"],
    },
    {
        "id": "RM0351",
        "vendor": "ST",
        "family": "STM32L4",
        "chips": ["STM32L476", "STM32L431", "STM32L4"],
        "title_zh": "STM32L47x/48x/49x/4Ax 低功耗参考手册",
        "title_en": "STM32L47x/48x/49x/4Ax Ultra-Low-Power Reference Manual",
        "doc_type": "Reference Manual",
        "lang": "EN",
        "official_url": "https://www.st.com/resource/en/reference_manual/rm0351-stm32l47xxx-stm32l48xxx-stm32l49xxx-and-stm32l4axxx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=RM0351",
        "direct_import": False,
        "starter_included": False,
        "tags": ["stm32", "l4", "l476", "rm0351", "low-power"],
    },
    {
        "id": "RM0444",
        "vendor": "ST",
        "family": "STM32G0",
        "chips": ["STM32G030", "STM32G070", "STM32G071", "STM32G0"],
        "title_zh": "STM32G0x1 高性价比参考手册（Cortex-M0+ / 64MHz）",
        "title_en": "STM32G0x1 Reference Manual (Cortex-M0+ / 64MHz)",
        "doc_type": "Reference Manual",
        "lang": "EN",
        "official_url": "https://www.st.com/resource/en/reference_manual/rm0444-stm32g0x1-advanced-armbased-32bit-mcus-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=RM0444",
        "direct_import": False,
        "starter_included": False,
        "tags": ["stm32", "g0", "g030", "g071", "rm0444"],
    },
    {
        "id": "RM0385",
        "vendor": "ST",
        "family": "STM32F7",
        "chips": ["STM32F746", "STM32F767", "STM32F7"],
        "title_zh": "STM32F75xxx / F74xxx 参考手册（Cortex-M7 / 216MHz）",
        "title_en": "STM32F75xxx / F74xxx Reference Manual (Cortex-M7 / 216MHz)",
        "doc_type": "Reference Manual",
        "lang": "EN",
        "official_url": "https://www.st.com/resource/en/reference_manual/rm0385-stm32f75xxx-and-stm32f74xxx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=RM0385",
        "direct_import": False,
        "starter_included": False,
        "tags": ["stm32", "f7", "f746", "f767", "rm0385"],
    },
    {
        "id": "RM0456",
        "vendor": "ST",
        "family": "STM32U5",
        "chips": ["STM32U575", "STM32U585", "STM32U5"],
        "title_zh": "STM32U5 系列参考手册（Cortex-M33 / TrustZone / 160MHz）",
        "title_en": "STM32U5 Series Reference Manual (Cortex-M33 / 160MHz)",
        "doc_type": "Reference Manual",
        "lang": "EN",
        "official_url": "https://www.st.com/resource/en/reference_manual/rm0456-stm32u5-series-armbased-32bit-mcus-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=RM0456",
        "direct_import": False,
        "starter_included": False,
        "tags": ["stm32", "u5", "u575", "rm0456", "m33"],
    },
    {
        "id": "PM0214",
        "vendor": "ST",
        "family": "Cortex-M4",
        "chips": ["Cortex-M4", "STM32F3", "STM32F4", "STM32G4", "STM32L4"],
        "title_zh": "STM32 Cortex-M4 编程手册（CFSR / HFSR / NVIC / SCB 故障寄存器权威）",
        "title_en": "STM32 Cortex-M4 Programming Manual (CFSR / HFSR / NVIC / SCB)",
        "doc_type": "Programming Manual",
        "lang": "EN",
        "official_url": "https://www.st.com/resource/en/programming_manual/pm0214-stm32-cortexm4-mcus-and-mpus-programming-manual-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=PM0214",
        "direct_import": False,
        "starter_included": False,
        "tags": ["cortex-m4", "hardfault", "cfsr", "hfsr", "nvic", "pm0214"],
    },
    {
        "id": "ES0182",
        "vendor": "ST",
        "family": "STM32F4",
        "chips": ["STM32F405", "STM32F407", "STM32F417"],
        "title_zh": "STM32F405/407/417 官方芯片勘误表（I2C BUSY 锁死 / SPI / CAN）",
        "title_en": "STM32F405/407/417 Silicon Errata Sheet",
        "doc_type": "Errata",
        "lang": "EN",
        "official_url": "https://www.st.com/resource/en/errata_sheet/es0182-stm32f405407xx-and-stm32f415417xx-device-limitations-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=ES0182",
        "direct_import": False,
        "starter_included": True,
        "tags": ["stm32", "f407", "errata", "es0182", "i2c", "busy"],
    },
    {
        "id": "ES0430",
        "vendor": "ST",
        "family": "STM32G4",
        "chips": ["STM32G431", "STM32G474", "STM32G4"],
        "title_zh": "STM32G471/473/474/483/484 官方芯片勘误表",
        "title_en": "STM32G47x/48x Silicon Errata Sheet",
        "doc_type": "Errata",
        "lang": "EN",
        "official_url": "https://www.st.com/resource/en/errata_sheet/es0430-stm32g471xx473xx474xx483xx484xx-device-errata-stmicroelectronics.pdf",
        "cn_url": "https://www.stmcu.com.cn/Search?keyword=ES0430",
        "direct_import": False,
        "starter_included": False,
        "tags": ["stm32", "g474", "errata", "es0430"],
    },
    # --- Espressif ESP32 (Direct downloadable official PDFs!) ---
    {
        "id": "ESP32-S3-TRM-ZH",
        "vendor": "Espressif",
        "family": "ESP32-S3",
        "chips": ["ESP32-S3", "ESP32S3"],
        "title_zh": "ESP32-S3 技术参考手册（乐鑫官方简体中文 PDF 直链，支持一键在线导入）",
        "title_en": "ESP32-S3 Technical Reference Manual (Official Chinese PDF, 1-click import)",
        "doc_type": "Technical Reference",
        "lang": "ZH",
        "official_url": "https://www.espressif.com/sites/default/files/documentation/esp32-s3_technical_reference_manual_cn.pdf",
        "direct_import": True,
        "starter_included": False,
        "tags": ["esp32", "esp32-s3", "espressif", "wifi", "ble", "中文"],
    },
    {
        "id": "ESP32-TRM-ZH",
        "vendor": "Espressif",
        "family": "ESP32",
        "chips": ["ESP32"],
        "title_zh": "ESP32 技术参考手册（乐鑫官方简体中文 PDF 直链，支持一键在线导入）",
        "title_en": "ESP32 Technical Reference Manual (Official Chinese PDF, 1-click import)",
        "doc_type": "Technical Reference",
        "lang": "ZH",
        "official_url": "https://www.espressif.com/sites/default/files/documentation/esp32_technical_reference_manual_cn.pdf",
        "direct_import": True,
        "starter_included": False,
        "tags": ["esp32", "espressif", "wifi", "ble", "中文"],
    },
    {
        "id": "ESP32-C3-TRM-ZH",
        "vendor": "Espressif",
        "family": "ESP32-C3",
        "chips": ["ESP32-C3", "ESP32C3"],
        "title_zh": "ESP32-C3 RISC-V 技术参考手册（乐鑫官方简体中文 PDF 直链）",
        "title_en": "ESP32-C3 RISC-V Technical Reference Manual (Official Chinese PDF)",
        "doc_type": "Technical Reference",
        "lang": "ZH",
        "official_url": "https://www.espressif.com/sites/default/files/documentation/esp32-c3_technical_reference_manual_cn.pdf",
        "direct_import": True,
        "starter_included": False,
        "tags": ["esp32", "esp32-c3", "riscv", "espressif", "中文"],
    },
    # --- Raspberry Pi RP2040 / RP2350 (Direct downloadable official PDFs!) ---
    {
        "id": "RP2040-DS",
        "vendor": "Raspberry Pi",
        "family": "RP2040",
        "chips": ["RP2040", "Pico"],
        "title_zh": "RP2040 官方完整数据手册（PIO / Dual M0+，支持一键在线导入）",
        "title_en": "RP2040 Official Datasheet (PIO / Dual M0+, 1-click import)",
        "doc_type": "Datasheet",
        "lang": "EN",
        "official_url": "https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf",
        "direct_import": True,
        "starter_included": False,
        "tags": ["rp2040", "pico", "raspberrypi", "pio"],
    },
    {
        "id": "RP2350-DS",
        "vendor": "Raspberry Pi",
        "family": "RP2350",
        "chips": ["RP2350", "Pico 2"],
        "title_zh": "RP2350 官方完整数据手册（Dual M33 / Hazard3 RISC-V，支持一键在线导入）",
        "title_en": "RP2350 Official Datasheet (Dual M33 / RISC-V, 1-click import)",
        "doc_type": "Datasheet",
        "lang": "EN",
        "official_url": "https://datasheets.raspberrypi.com/rp2350/rp2350-datasheet.pdf",
        "direct_import": True,
        "starter_included": False,
        "tags": ["rp2350", "pico2", "raspberrypi", "m33", "riscv"],
    },
    # --- GigaDevice GD32 ---
    {
        "id": "GD32F10x-UM",
        "vendor": "GigaDevice",
        "family": "GD32F1",
        "chips": ["GD32F103", "GD32F10x"],
        "title_zh": "兆易创新 GD32F10x 用户手册与官方资料中心",
        "title_en": "GigaDevice GD32F10x User Manual & Resource Center",
        "doc_type": "User Manual",
        "lang": "ZH/EN",
        "official_url": "https://www.gigadevice.com.cn/zh-hans/product/mcu/arm-cortex-m3/gd32f103",
        "direct_import": False,
        "starter_included": False,
        "tags": ["gd32", "gd32f103", "gigadevice", "兆易创新", "国产"],
    },
    {
        "id": "GD32F4xx-UM",
        "vendor": "GigaDevice",
        "family": "GD32F4",
        "chips": ["GD32F407", "GD32F450", "GD32F470", "GD32F4xx"],
        "title_zh": "兆易创新 GD32F4xx 用户手册与官方资料中心（最高 240MHz）",
        "title_en": "GigaDevice GD32F4xx User Manual & Resource Center",
        "doc_type": "User Manual",
        "lang": "ZH/EN",
        "official_url": "https://www.gigadevice.com.cn/zh-hans/product/mcu/arm-cortex-m4/gd32f470",
        "direct_import": False,
        "starter_included": False,
        "tags": ["gd32", "gd32f407", "gd32f470", "gigadevice", "兆易创新", "国产"],
    },
    # --- WCH 沁恒 CH32V ---
    {
        "id": "CH32V307-RM",
        "vendor": "WCH",
        "family": "CH32V",
        "chips": ["CH32V307", "CH32V305", "CH32V203", "CH32V003"],
        "title_zh": "沁恒 CH32V307 / CH32V203 / CH32V003 RISC-V 官方应用手册下载页",
        "title_en": "WCH CH32V307 / CH32V203 / CH32V003 RISC-V Official Manuals",
        "doc_type": "Reference Manual",
        "lang": "ZH/EN",
        "official_url": "https://www.wch.cn/downloads/CH32FV2x_V3xRM_PDF.html",
        "direct_import": False,
        "starter_included": False,
        "tags": ["ch32", "ch32v307", "ch32v003", "wch", "沁恒", "riscv", "国产"],
    },
    # --- NXP / TI / Nordic ---
    {
        "id": "NXP-IMXRT",
        "vendor": "NXP",
        "family": "i.MX RT / LPC / S32K",
        "chips": ["MIMXRT1060", "MIMXRT1050", "LPC55S69", "S32K144"],
        "title_zh": "NXP i.MX RT1060 / LPC / S32K 官方参考手册文档库",
        "title_en": "NXP i.MX RT / LPC / S32K Official Reference Manuals",
        "doc_type": "Reference Manual",
        "lang": "EN",
        "official_url": "https://www.nxp.com/products/processors-and-microcontrollers/arm-microcontrollers/i-mx-rt-crossover-mcus/i-mx-rt1060-crossover-mcu-with-arm-cortex-m7-core:i.MX-RT1060#documentation",
        "direct_import": False,
        "starter_included": False,
        "tags": ["nxp", "rt1060", "imxrt", "lpc", "s32k"],
    },
    {
        "id": "TI-C2000",
        "vendor": "TI",
        "family": "C2000 / MSPM0",
        "chips": ["TMS320F280049", "TMS320F28379D", "MSPM0G3507"],
        "title_zh": "TI C2000 (F280049 / F28379D) & MSPM0 官方技术参考手册",
        "title_en": "TI C2000 (F280049 / F28379D) & MSPM0 Technical Reference Manuals",
        "doc_type": "Technical Reference",
        "lang": "EN",
        "official_url": "https://www.ti.com/product/TMS320F280049#tech-docs",
        "direct_import": False,
        "starter_included": False,
        "tags": ["ti", "c2000", "f280049", "mspm0", "dsp", "motor"],
    },
    {
        "id": "NORDIC-NRF52",
        "vendor": "Nordic",
        "family": "nRF52 / nRF53 / nRF54",
        "chips": ["nRF52840", "nRF52832", "nRF5340", "nRF54L15"],
        "title_zh": "Nordic nRF52840 / nRF5340 / nRF54L15 官方产品规格书",
        "title_en": "Nordic nRF52840 / nRF5340 / nRF54L15 Product Specifications",
        "doc_type": "Product Spec",
        "lang": "EN",
        "official_url": "https://docs.nordicsemi.com/bundle/ps_nrf52840/page/keyfeatures_html5.html",
        "direct_import": False,
        "starter_included": False,
        "tags": ["nordic", "nrf52", "nrf52840", "nrf5340", "ble"],
    },
    # --- Popular Sensors & Motor / Power Drivers ---
    {
        "id": "ICM42688P-MPU6050",
        "vendor": "TDK InvenSense",
        "family": "IMU Sensor",
        "chips": ["MPU6050", "ICM-42688-P", "BMI088"],
        "title_zh": "MPU6050 / ICM-42688-P / BMI088 六轴 IMU 数据手册检索",
        "title_en": "MPU6050 / ICM-42688-P / BMI088 6-Axis IMU Datasheets",
        "doc_type": "Sensor Datasheet",
        "lang": "EN",
        "official_url": "https://invensense.tdk.com/download-pdf/icm-42688-p-datasheet/",
        "direct_import": False,
        "starter_included": False,
        "tags": ["imu", "mpu6050", "icm42688", "bmi088", "sensor", "传感器"],
    },
    {
        "id": "DRV8323-TMC2209",
        "vendor": "TI / ADI Trinamic",
        "family": "Motor Driver",
        "chips": ["DRV8323", "TMC2209", "INA240"],
        "title_zh": "DRV8323 三相无刷栅极驱动 / TMC2209 / INA240 电机电源芯片手册",
        "title_en": "DRV8323 3-Phase Gate Driver / TMC2209 / INA240 Datasheets",
        "doc_type": "Driver Datasheet",
        "lang": "EN",
        "official_url": "https://www.ti.com/lit/ds/symlink/drv8323.pdf",
        "direct_import": True,
        "starter_included": False,
        "tags": ["drv8323", "tmc2209", "ina240", "motor", "bldc", "foc", "驱动"],
    },
    {
        "id": "W25Q128JV",
        "vendor": "Winbond",
        "family": "NOR Flash",
        "chips": ["W25Q128", "W25Q128JV", "W25Q64"],
        "title_zh": "华邦 W25Q128JV / W25Q64 SPI NOR Flash 官方数据手册",
        "title_en": "Winbond W25Q128JV / W25Q64 SPI NOR Flash Datasheet",
        "doc_type": "Memory Datasheet",
        "lang": "EN",
        "official_url": "https://www.winbond.com/resource-files/w25q128jv%20revf%2003272018%20plus.pdf",
        "direct_import": True,
        "starter_included": False,
        "tags": ["w25q128", "w25q64", "flash", "spi", "winbond"],
    },
]


def search_manual_catalog(query: str = "", vendor: str = "") -> dict[str, Any]:
    """Filter curated manuals and return vendor search portal URLs."""
    q = (query or "").strip().lower()
    v = (vendor or "").strip().lower()
    items = []
    for entry in MANUAL_CATALOG:
        if v and v != "all" and v not in entry["vendor"].lower():
            continue
        if q:
            hay = " ".join([
                entry["id"],
                entry["vendor"],
                entry["family"],
                entry["title_zh"],
                entry["title_en"],
                " ".join(entry.get("chips", [])),
                " ".join(entry.get("tags", [])),
            ]).lower()
            tokens = [tok for tok in re.split(r"[\s,;/]+", q) if tok]
            if not all(tok in hay for tok in tokens):
                continue
        items.append(entry)

    raw_q = (query or "").strip()
    vendors = sorted({e["vendor"] for e in MANUAL_CATALOG})
    portals = []
    for p in VENDOR_PORTALS:
        url = p["url"]
        if raw_q and p.get("search_template"):
            from urllib.parse import quote
            url = p["search_template"].format(query=quote(raw_q))
        portals.append({**p, "resolved_url": url})

    return {
        "query": query,
        "vendor": vendor,
        "vendors": vendors,
        "total": len(items),
        "items": items,
        "portals": portals,
        "starter_available": STARTER_DIR.is_dir() and any(STARTER_DIR.glob("*.pdf")),
    }


def list_starter_pdfs() -> list[Path]:
    """Return built-in starter manual PDFs shipped inside the Python package."""
    if not STARTER_DIR.is_dir():
        return []
    return sorted(STARTER_DIR.glob("*.pdf"))


def seed_starter_manuals(
    index: Any,
    data_dir: Path,
    *,
    force: bool = False,
) -> list[dict[str, Any]]:
    """Copy & index built-in starter manuals into `<data_dir>/starter_manuals/`.

    When `force=False`, seeds only once per `data_dir` (controlled by `.starter_seeded`)
    so users who later delete the starter PDFs will not have them forced back.
    """
    marker = data_dir / ".starter_seeded"
    if not force and marker.exists():
        return []

    pdfs = list_starter_pdfs()
    if not pdfs:
        return []

    target_dir = data_dir / "starter_manuals"
    target_dir.mkdir(parents=True, exist_ok=True)
    indexed: list[dict[str, Any]] = []
    for src in pdfs:
        dst = target_dir / src.name
        try:
            if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                shutil.copy2(src, dst)
            meta = index.index_pdf(dst, doc_id=dst.stem)
            indexed.append(meta)
        except Exception as exc:
            indexed.append({"doc_id": dst.stem, "status": "error", "error": str(exc)})

    if any(item.get("status") != "error" for item in indexed):
        try:
            marker.write_text("seeded\n", encoding="utf-8")
        except Exception:
            pass
    return indexed


def _sanitize_pdf_filename(url: str, suggested_name: str | None = None) -> str:
    raw = (suggested_name or "").strip()
    if not raw:
        from urllib.parse import urlparse, unquote
        path_name = Path(unquote(urlparse(url).path)).name
        raw = path_name or "downloaded_manual.pdf"
    safe = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "_", raw).strip("._")
    if not safe:
        safe = "downloaded_manual"
    if not safe.lower().endswith(".pdf"):
        safe += ".pdf"
    return safe


_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")
_NUMERIC_IP_RE = re.compile(r"^(?:0x[0-9a-f]+|0[0-7]*|\d+)(?:\.(?:0x[0-9a-f]+|0[0-7]*|\d+)){0,3}$")
_NON_PUBLIC_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home", ".arpa")


def _validate_remote_url_target(url: str) -> None:
    """Validate URL scheme and ensure every DNS-resolved IP is globally routable (anti-SSRF).

    Allows RFC 2544 fake-IP (`198.18.0.0/15`) ONLY when returned by DNS for a genuine public
    domain name (used by Clash / Mihomo / Sing-Box / Surge TUN fake-ip proxies), while still
    blocking literal `198.18.x.x` URLs and all loopback/LAN/metadata addresses.
    """
    clean_url = (url or "").strip()
    parsed = urllib.parse.urlparse(clean_url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("URL must start with http:// or https://")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("URL is missing a valid hostname.")
    if host in {"localhost", "localhost.localdomain"} or host.endswith(_NON_PUBLIC_SUFFIXES):
        raise ValueError(f"Refusing to download from loopback/local hostname: {host!r}")

    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)

    def _check_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_fake_ip: bool) -> None:
        if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
            ip_obj = ip_obj.ipv4_mapped
        if ip_obj.is_global:
            return
        if allow_fake_ip and isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _FAKE_IP_NET:
            return
        raise ValueError(f"Refusing to download from non-public/private/loopback address: {host!r} ({ip_obj})")

    # Check literal IPs first (never allow non-global literal IPs, including 198.18.0.0/15)
    ip_literal: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None
    if ip_literal is not None:
        _check_ip(ip_literal, allow_fake_ip=False)
        return

    is_public_domain = "." in host and not _NUMERIC_IP_RE.match(host)

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Unable to resolve hostname {host!r}: {exc}") from exc
    if not infos:
        raise ValueError(f"Unable to resolve hostname {host!r}: no addresses returned")
    for info in infos:
        addr = info[4][0]
        # Strip IPv6 zone index if present
        addr_clean = addr.split("%", 1)[0]
        _check_ip(ipaddress.ip_address(addr_clean), allow_fake_ip=is_public_domain)


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Enforce SSRF target validation on every HTTP redirect hop."""

    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_remote_url_target(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_pdf_from_url(
    url: str,
    dest_dir: Path,
    *,
    filename: str | None = None,
    timeout_s: int = 60,
) -> Path:
    """Download a remote PDF URL into `dest_dir` with SSRF, redirect, `%PDF-` header & size checks."""
    clean_url = (url or "").strip()
    _validate_remote_url_target(clean_url)

    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _sanitize_pdf_filename(clean_url, filename)
    out_path = dest_dir / safe_name
    tmp_path = dest_dir / f".{safe_name}.part"

    req = urllib.request.Request(
        clean_url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 mcu-docs-mcp/0.9.8",
            "Accept": "application/pdf,application/octet-stream,*/*;q=0.8",
        },
    )
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    try:
        with opener.open(req, timeout=timeout_s) as resp:
            final_url = getattr(resp, "geturl", lambda: clean_url)()
            if final_url and final_url != clean_url:
                _validate_remote_url_target(final_url)
            content_length = resp.headers.get("Content-Length")
            if content_length:
                try:
                    cl_int = int(content_length)
                except ValueError:
                    cl_int = 0
                if cl_int > MAX_PDF_DOWNLOAD_BYTES:
                    raise ValueError(f"PDF exceeds 80 MB limit ({cl_int // (1024 * 1024)} MB).")

            total = 0
            first_chunk = b""
            with tmp_path.open("wb") as fp:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    if not first_chunk:
                        first_chunk = chunk[:16]
                        if not first_chunk.lstrip().startswith(b"%PDF-"):
                            raise ValueError(
                                "该网址返回的不是直接 PDF 文件（可能官网需要浏览器人机校验或跳转登录）。"
                                "请点击「官网下载」用浏览器保存 PDF 后，直接拖入阅读器即可建索引。"
                            )
                    total += len(chunk)
                    if total > MAX_PDF_DOWNLOAD_BYTES:
                        raise ValueError("Downloaded file exceeds 80 MB safety limit.")
                    fp.write(chunk)
    except urllib.error.HTTPError as exc:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"HTTP {exc.code} 无法直链下载（部分芯片官网如 st.com 有反爬限制，请点击「官网下载」在浏览器保存后拖入阅读器）。"
        ) from exc
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    tmp_path.replace(out_path)
    return out_path
