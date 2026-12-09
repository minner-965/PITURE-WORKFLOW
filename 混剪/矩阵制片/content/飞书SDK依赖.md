# 飞书 SDK 依赖与适配

本项目调用 [飞书官方 Python SDK](https://github.com/larksuite/oapi-sdk-python)，MIT 许可；版本锁定 `lark-oapi==1.9.0`，wheel SHA-256 `0ca3bc134714a8d96316fdcf9fac9bf909ffd644ca6c1b12ffb4fa633a983da9`，与 [PyPI 版本元数据](https://pypi.org/pypi/lark-oapi/1.9.0/json) 一致。调用入口为 `lark_oapi.Client.builder` 和 `lark_oapi.api.bitable.v1` 的 app_table_field、app_table_record。

`vendor/feishu-python` 是使用工作区 Python 3.12 Windows x64 安装的隔离依赖，SDK 与其依赖随项目构建复制到 Resources/Brand/vendor/feishu-python；仅启用适配器时才加入模块搜索路径。依赖固定为：anyio 4.16.0、certifi 2026.11.20、charset-normalizer 3.5.3、h11 0.16.0、httpcore 1.0.9、httpx 0.29.0、idna 3.21、pycryptodome 4.7.0、requests 2.34.2、requests-toolbelt 1.0.0、typing-extensions 4.16.0、urllib3 2.8.0、websockets 15.0.1。

使用 `python -m unittest test_feishu_adapter` 在模拟传输上验证分页、保留元数据、只新增缺失字段、记录 CRUD、幂等令牌和错误分类；不会访问真实飞书表格。URL 当前只支持可信域名的 `/base/<app_token>?table=<table_id>`，不猜测 wiki 节点对应的 app_token。

