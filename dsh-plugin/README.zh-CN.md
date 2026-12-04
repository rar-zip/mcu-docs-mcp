# `dsh-mcu-docs` — MCU 芯片手册与硬件审计助手（DeepSeek Harness 原生插件）

面向 STM32 / MCU 嵌入式工程师的 **DeepSeek Harness (`dsh`)** 原生插件：在左侧栏提供独立的 **「MCU 助手」** 整页工作台与内嵌高清 PDF 行级高亮阅读器，同时向对话模型提供 10 个确定性硬件检索、时序计算与工程审查工具。

## 装完就能做什么？（30 秒看懂）

安装启用后，直接点击 DeepSeek Harness **左侧栏「MCU 助手」** 即可看到完整中文页面：

1. **🧭 功能与用法**：一目了然查看 6 大硬件能力，每项附可直接复制给 AI 的中文问法；
2. **📖 手册阅读器**：直接内嵌高清 PDF 阅读器（支持跨手册搜索、`Ctrl+滚轮`无级高清缩放、拖放上传 PDF、点击行高亮与一键复制精确引用）；在聊天框让 AI 查手册时，此处会自动同步跳转到对应高亮页；
3. **📂 资料库与芯片**：粘贴本地 PDF 文件或文件夹路径一键导入建索引；自动识别工作区 `.ioc` 芯片型号并一键拉取 ST 官方 CMSIS-SVD 与引脚复用 XML；
4. **⚡ 实时快查**：无需发聊天消息，直接验证本地引擎并快查手册、寄存器/0x 地址与引脚复用。

## 安装步骤

### 1. 在 DeepSeek Harness 插件市场安装
在 DSH 的 `dsh-market` 插件市场中搜索 **`dsh-mcu-docs`** 点击安装即可（或使用命令 `dsh plugin add dsh-mcu-docs`）。

### 2. 安装本机 Python 硬件引擎（仅需一次）
插件界面开箱即用；PDF 渲染与硬件计算引擎依赖轻量 Python 包 `mcu-docs-mcp`：

```bash
pip install git+https://github.com/rar-zip/mcu-docs-mcp.git
```

安装完成后，在左侧栏「MCU 助手」点右上角 **「刷新状态」** 即可立刻就绪，无需重装插件。

## AI 自动调用的 10 个硬件工具

平时只需像聊天一样用中文提问，AI 会自动调用以下工具并给出 `[DocID §章节, P.页码, L.行号]` 引用：

- `mcu_search_manual`：检索中英文 PDF 参考手册、数据手册与勘误表
- `mcu_open_manual_viewer`：同步定位并高亮左侧栏「手册阅读器」中的对应页与行
- `mcu_index_pdf_manual`：导入单个本地 PDF 或整个手册目录
- `mcu_lookup_register`：查询 CMSIS-SVD 寄存器定义、32 位地址反查与实测值逐位解码
- `mcu_lookup_pin_af`：查询 ST 官方 GPIO 引脚复用通道（AF）
- `mcu_calc_peripheral_timing`：精确计算 `TIMx_BDTR.DTG[7:0]` 死区、PWM `PSC/ARR/CCR`、串口 `BRR`、`CAN_BTR`、`FDCAN NBTP/DBTP`
- `mcu_decode_fault_registers`：逐位解析 Cortex-M `CFSR / HFSR / BFAR / MMFAR` 死机故障寄存器
- `mcu_diff_project_configs`：语义对比改前/改后 CubeMX `.ioc` 与 Keil `.uvprojx`
- `mcu_audit_project`：交叉审计总线超频、互补 PWM 直通、CAN 时序、引脚与勘误表
- `mcu_fetch_stm32_data`：一键拉取指定 STM32 型号官方 SVD 与引脚 XML
