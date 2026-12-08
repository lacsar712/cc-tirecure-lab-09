# 轮胎硫化台 · cc-tirecure-lab

其他垂类 · 轮胎硫化台（从零新建，禁同皮换骨）。

- 端口：**14400**
- 栈：quart
- 导航壳：top / 主题 vulcan
- 主链：生胎入模 → 硫化批 → 温压曲线 → 硫变仪读点 → 出模冷却 → 均匀性测 → 动平衡复检 → 出厂硫化签
- 登录：`dispatcher` / `tirecure`；`observer` / `tirecure`
- 禁同骨：F0累计/装罐/铅封/窑火硬度/试块破型/游丝等时/层压抽真空/鞣制灰碱
- 15 切口：`题库/tirecure_15切口规划_20261206.md`

```powershell
cd claude-workspace/scripts
python _smoke_lab_access.py --dir ..\cc-tirecure-lab --keep-up
```
