# NIKKE 资讯助手 v1.4.8

- 扩展「关闭翻译模型思考」的自动识别范围，新增 Gemini、GPT-5、GPT-6、OpenAI o 系列和 GLM。支持的模型会请求关闭思考，无法关闭时尽量降低推理强度。
- 支持通过 AstrBot 原生 Gemini 客户端为单次翻译设置思考预算或档位，保留共享聊天配置。
- OpenAI 兼容接口新增 `reasoning_none`、`reasoning_minimal` 和 `reasoning_low` 三种手动方式，方便使用自定义模型名的服务。接口明确拒绝思考参数时，按默认模式重试一次。

在「国际服非中文动态翻译」中开启「关闭翻译模型思考」，将接口方式设为 `auto`，自定义参数留空即可使用自动适配。具体支持范围见[配置说明](https://github.com/guxinghuahuo/astrbot_plugin_nikke/blob/v1.4.8/docs/configuration.md)。

下载 `astrbot_plugin_nikke-v1.4.8.zip`，在 AstrBot 插件管理中更新并重载插件。校验值见 `.sha256` 附件。
