# 版框接口与原页面流程对比证据

结论见 [全量一致性报告](../../2026-11-27-正文版框模型接入与全量一致性对比.md)。

- `summary.json`：最终 867 页汇总，分全量、训练、验证、独立测试；包括失败页和旧规则兼容检查。
- `provenance.json`：固定权重、页面标注、算法指纹及实际推理参数。
- `page-differences.json`：每页的空格、大字保护行、居中行差集、圈匹配及最大几何差异。以规则为一侧，并不代表真值。
- `baseline-source-hashes.json`：改造前工作区规则源码；包含当时已有且本轮保留的未提交修订。
- `implementation-hashes.json`：最终集成源码及测试文件哈希。后端文件与实际评测快照逐文件相同。
- `verification.json`：完整结果回传、源码核对、两轮逐页比较一致性记录。
- `examples/`：代表性分歧页两套完整识别输出。
- `difference-preview.jpg`：@363、@626、@578、@851 两套网格与差异空格叠加。
- `ring-difference-crops.jpg`：@851 的额外误检，以及 @1042、@1137 的已知标签分歧原图裁片。
- `http-verification.json`、`missing-weight-fallback.json`：实际 HTTP 请求与缺失权重兜底检查。
- `backend-tests.log`、`provider-tests.log`、`frontend-tests.log`、`frontend-provider-tests.log`、`build.log`：检查记录。前端主回归 175 项，加上新策略测试后单独重跑该文件 15 项；去重后当前覆盖为 176 项。

完整 867 页原始结果在 `var/frame-integration/comparison-final/`，包括每页 384 个小格的全部差异及两套识别 JSON。该目录和模型权重不加入 Git。全部对比只读扫描图与冻结清单，没有修改 `.gj`。
