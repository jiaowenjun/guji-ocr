# 几何评测源代码快照

这些文件保存冻结本评测集时使用的测量、辅助审阅和定稿代码。
2026-11-30 目录迁移时从迁移前工作树归档；字节分别与 `../blind/audit.json`
的 `auditor_sha256`、`../assisted/audit.json` 的 `script_sha256`、
`../../annotations.json` 的 `provenance.finalizer_sha256` 一致。

当前可运行入口仍在仓库 `tools/dataset/`。快照保留历史目录和参数，供复核来源，
不随当前目录或算法修改；测试对快照验证历史哈希，不要求当前工具永久冻结。
