# 美国国债到期看板

交互式周度、月度、年度国债存量到期分布。来源为美国财政部 MSPD Entire.xls。

## 使用

网页入口 `docs/index.html`，可本地双击打开。支持日期范围、债券类型、单位切换及 CSV 下载。周度按周一至周日，首尾可能为不完整周。原始单位百万美元。

顶部同时展示 Summary 的全部国债、Marketable、Nonmarketable 总量及公众/政府内部持有构成，并与到期图的实际覆盖余额区分。双击月份柱子或明细行可展开该期间逐只债券（CUSIP、类别、到期日、余额、占比）；手机可点击“查看债券”。详情遵循当前筛选，支持下载。

纳入 Bills / Notes / Bonds / TIPS / FRNs 五类未到期可流通国债，不重复计算增发，不叠加 STRIPS。TIPS 为报告期通胀调整余额。FFB Various 到期余额和已到期余额单列；非流通债务不纳入到期分布。不含未来新增发行、再融资和付息。

## 自动更新与发布

在 Settings → Pages → Build and deployment → Source 选择 **GitHub Actions**，再到 Actions → Update Treasury dashboard → Run workflow。首次需完成这一项仓库设置。

此后每月 10 日北京时间 10:23（UTC 02:23）获取最新报告，核对五类小计及总额，再发布 Pages。每次检查使用当时最新的报告。若月报在检查日之后发布，可手动运行工作流。源数据不可用或核对失败时任务报错，线上保留上次成功版本。页面标注数据截至日期与最近成功核对时间。

GitHub 定时运行可能延迟；公开仓库连续60天无活动可能被停用，更新成功提交数据可保持仓库活跃。长时间源站故障后应查看 Actions 并手动恢复任务。无需个人令牌或第三方数据库。

## 本地更新

```sh
pip install -r requirements.txt
python update.py
# 或使用已下载月报
python update.py --input /path/to/MonthlyStatementPublicDebt_Entire_202609.xls
python test_data.py
```

更新仅在解析与全部核对通过后写入数据。`docs/data.json` 为原始百万美元数据，`docs/data.js` 为支持本地直接打开的同一份数据。定时任务失败不会进入部署步骤。

官方来源：https://fiscaldata.treasury.gov/datasets/monthly-statement-public-debt/detail-of-treasury-securities-outstanding
