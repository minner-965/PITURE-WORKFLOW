# Test plan

- Production audio settings: read both registered voice versions via the installed command, preview a registered voice, and toggle the shared music option in an isolated content database. Check that the approval fingerprint, brand and dictionary bytes remain identical across settings changes.

- Backend: use actual MixCut publishing services against a temporary migrated SQLite fixture; verify list, file import, test-task marking, pure scheduler preview, edit and one-task confirmation. No real online upload in tests.
- Guard: wrong account, SHA, platform, task ID or status must reject; no bulk implicit confirm.
- E2E: execute installed `cli-anything-mixcut` subprocess, JSON result, nonzero errors, temporary database; verify target task readback and unchanged unrelated drafts.
- Current real GUID inspection must be read-only. Never use GUI automation or direct SQL writes as business actions.

## 完整口播接口

安装的 CLI 已显示 content 和 content batch 命令帮助。接口直接调用内容工作室，
生成、出片和收件依赖已部署的对应后端版本。2026-12-01 只读 list 测试在旧后端
因缺少 drafts 返回错误，不能据此认为新接口已通过端到端验证。
