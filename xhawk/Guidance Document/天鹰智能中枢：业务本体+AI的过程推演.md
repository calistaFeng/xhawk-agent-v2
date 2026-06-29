# 天鹰智能中枢：业务本体\+AI的过程推演

# 本体业务闭环验证

[业务闭环验证：D:\documents\xhawk_agent\xhawk\Guidance Document\业务闭环验证：超储诊断和动作执行.md](https://fxfl684lngi.feishu.cn/docx/Lo2rdCEZMoNiKrxqYl8cRropnqg)

# 更新的数据表设计

[日昇昌\_SCM本体数据表\_元设计文档\_V3\.5](https://fxfl684lngi.feishu.cn/base/FzkSbRg0NaHcEFsIZ0vcMf0NnrC)

# 1、全局仓网L1层级诊断过程的推演

**L1用于回答五个核心问题**：

1. 当前库存总体是否异常？
2. 异常属于哪一类？
3. 哪些品类最值得优先关注？
4. 为什么会得出这个判断？
5. 下一步应下钻到哪一层处理？

## L1层级 负责

• 区域仓群/全局库存健康总览

• 主状态判定（Status）

• 风险标签识别（Tags）

• 关键指标摘要

• 异常品类TOP N（只到品类层，不默认展开SKU层）

• 趋势判断

• 证据链解释

• 下钻导航

• 建议动作输出（仅建议，不默认自动执行）

## L1层级不负责

• SKU逐条明细处置

• 仓间调拨方案细排

• 批次级执行编排

• ERP/WMS/OMS指令自动闭环

• 执行状态回执跟踪

以上职责归属：L2品类结构诊断、L3 SKU风险识别、L4仓网调拨优化、L5批次效期与执行处置、Action Center动作审批与执行闭环。

## L1层级的输入和输出

![image-20260605170515883](C:\Users\字帅\AppData\Roaming\Typora\typora-user-images\image-20260605170515883.png)

## L1层级的交互过程

![img](file:///C:/Users/字帅/Pictures/image.png)

![img](file:///C:/Users/字帅/Pictures/image%20(1).png)

---

# 2、品类 L2层级诊断过程的推演

不是让供应链管理人员"看报表找问题"，而是通过天鹰智能中枢的本体层把分散在ERP/WMS/SCM的原始数据，翻译成了"品类健康度"的统一语义，通过AI Agent把"品类健康度"翻译成了"做什么、为什么做、不做的后果、试了会怎样"的行动智能。

**价值呈现：在本体\+AI加持下，在L2层级实现了**

• 从"三个品类异常"到"13个SKU级问题"的精准定位

• 从"库存有点高"到"结构性失衡根因"的深度穿透

• 从"凭经验决策"到"What\-if模拟\+三方案对比"的科学决策

• 从"事后处理"到"风险消除"的前置管控——在水蜜桃85%报废前启动清仓，在牛肉块断供前完成调拨

## L2层级 负责：

•承接L1的异常品类TOPn，对每一品类执行内部结构分析——是核心SKU积压还是长尾SKU压资金？短保品中哪类恶化最快？品类角色与生命周期参数是否错配？

## L2层级不负责：

•SKU级风险判定（L3负责）

仓间调拨排程（L4负责）

批次级执行（L5负责）

## L2层级的输入和输出

![image-20260605170600366](C:\Users\字帅\AppData\Roaming\Typora\typora-user-images\image-20260605170600366.png)

## L2层级的深度探究

L2层级的"深度探究"（如"如果我不调拨牛肉块7天后会怎样"）本质上是一个假设验证任务。这类任务是否需要写回本体做跟踪？答案是：取决于探究的产出。

| **探究类型**         | **是否持久化** | **持久化位置**              | **理由**       |
| -------------------------- | -------------------- | --------------------------------- | -------------------- |
| What\-if模拟（形成决策）   | 是                   | ds\_action\_item                  | 产生了可执行方案     |
| 参数调整测算（需实施）     | 是                   | ds\_replenishment\_policy变更记录 | 参数变更是生产变更   |
| 三方案对比（选中方案）     | 是                   | ds\_action\_item                  | 选中的方案需执行跟踪 |
| 纯探索性追问（未形成决策） | 否                   | Agent日志                         | 仅为信息获取         |
| 反问/质疑（已解答）        | 否                   | Agent日志                         | 对话上下文，无需跟踪 |

### 肉类原料的L2层级深度诊断：

Step 1 品类基础数据：肉类角色=Star（战略品类），角色系数1\.3，目标周转5天，最大库存倍率8\.0。作为战略品类，肉类本应享有更高的库存容忍度，但当前仍超出合理范围。

Step 2 库存数据：品类库存金额492,207元，涉及6个SKU。

Step 3 实际周转天数：近30天日均销售成本48,733元，实际周转=492,207/48,733=10\.10天。

Step 4 生命周期系数：6个SKU中五花肉\(Growth\)、鸡腿肉\(Growth\)、里脊肉\(Maturity\)、牛腩\(Maturity\)、猪排骨\(Maturity\)、羊肉卷\(Decline\)。品类生命周期综合系数=1\.0167。

Step 5 品类DII = \(10\.10/\(5×1\.3×1\.0167\)\)×100 = 152\.8，处于超储警告区间。

Step 6 超储判定：修正后最大库存=2,534,134元，实际库存492,207元未超最大库存，但周转天数10\.10 \> 修正目标6\.61天，触发关注状态。

Step 7 核心SKU缺货分析（关键发现）：

• 核心SKU总数：3个

• 缺货核心SKU：1个

• 核心SKU缺货率：33\.3%

• 缺货明细：MAT\-ME\-003\(牛腩\)，库存=492，安全库存=497，缺口=5

Step 8 长尾SKU积压分析：长尾判定阈值9\.91天，积压金额203,003元，占品类超额119\.3%。猪排骨\(周转35\.1天/超额63,158元\)、羊肉卷\(周转158\.8天/超额139,845元\)。

Step 9 衰退期SKU积压：羊肉卷\(Decline期\)积压139,845元，占超额82\.2%。

Step 10 高风险SKU TOP3：羊肉卷\(超额139,845元/Decline\)、鸡腿肉\(超额75,537元/Growth\)、猪排骨\(超额63,158元/Maturity\)。

### 水果品类的L2层级深度诊断：

对水果品类执行10步诊断：

Step 1 品类基础数据：水果角色=Watch（需密切监控品类），角色系数0\.8，目标周转4天，最大库存倍率7\.0。Watch品类本应严控库存。

Step 2 库存数据：品类库存金额483,467元，涉及6个SKU。

Step 3 实际周转天数：日均销售成本26,133元，实际周转=483,467/26,133=18\.50天。

Step 4 生命周期系数：红富士苹果\(Maturity\)、香蕉\(Maturity\)、巨峰葡萄\(Growth\)、西瓜\(Intro\)、橙子\(Maturity\)、水蜜桃\(Decline\)。综合系数=0\.9833。

Step 5 品类DII = \(18\.50/\(4×0\.8×0\.9833\)\)×100 = 587\.9——严重超储。

Step 6 超储判定：修正目标天数=3\.15天，实际18\.50天远超目标。超额金额401,237元，贡献L1比例11\.02%。

Step 7 核心SKU缺货分析：核心SKU总数3个，缺货0个，缺货率0\.0%。所有核心SKU库存正常。

Step 8 长尾SKU积压：判定阈值4\.72天，积压金额285,421元，占超额71\.1%。橙子\(周转90\.7天/超额97,944元\)、水蜜桃\(周转392\.8天/超额187,477元\)。

Step 9 衰退期SKU积压：水蜜桃\(Decline期\)积压187,477元，占超额46\.7%。

Step 10 高风险SKU TOP3：水蜜桃\(超额187,477元/Decline/周转392\.8天\)、橙子\(超额97,944元/Maturity/周转90\.7天\)、西瓜\(超额87,733元/Intro/周转34\.5天\)。

### 蔬菜品类的L2层级深度诊断：

天鹰对蔬菜品类执行10步诊断：

Step 1 品类基础数据：蔬菜角色=Normal，角色系数1\.0，目标周转3天，最大库存倍率6\.0。

Step 2 库存数据：品类库存金额536,095元，涉及6个SKU。

Step 3 实际周转天数：日均销售成本20,230元，实际周转=536,095/20,230=26\.50天。

Step 5 品类DII = \(26\.50/\(3×1\.0×0\.9833\)\)×100 = 898\.3——严重超储，全品类最高。

Step 7 核心SKU缺货分析：核心SKU总数2个，缺货0个，缺货率0\.0%。

Step 8 长尾SKU积压：判定阈值4\.42天，积压金额388,139元，占超额81\.5%。胡萝卜\(周转144\.2天/超额134,977元\)、白萝卜\(周转628\.1天/超额253,162元\)。

Step 9 衰退期SKU积压：胡萝卜\(Decline期\)积压134,977元，占超额28\.3%。

Step 10 高风险SKU TOP3：白萝卜\(超额253,162元/周转628\.1天\)、胡萝卜\(超额134,977元/Decline/周转144\.2天\)、菠菜\(超额31,853元/周转10\.7天\)。

## L2层级交互过程示例和下钻的路径

## L2层级的沙箱需求

| **场景**          | **沙箱输入**                   | **沙箱输出**                | **触发条件**         |
| ----------------------- | ------------------------------------ | --------------------------------- | -------------------------- |
| What\-if模拟（7天预测） | 当前库存\+在途PO\+FC预测\+不调拨假设 | 7天后库存位置\+断供概率\+报废金额 | 用户问"如果不处理会怎样"   |
| 参数调整影响测算        | 新角色系数/生命周期系数\+当前库存    | 新DII\+新超额金额\+新目标天数     | 用户问"如果调整参数会怎样" |
| 采购策略仿真            | 新PO订货量\+需求预测                 | 周转天数变化\+缺货概率变化        | 用户问"如果少订50%会怎样"  |
| 调拨方案多方案对比      | 多组调拨方案（数量/源仓/目标仓）     | 各方案净收益\+时效\+风险          | 用户问"哪个方案最好"       |
| 季节性系数模拟          | 不同季节性调整系数（1\.0/1\.3/1\.5） | 最大库存变化\+安全库存变化        | 用户问"旺季备货多少合适"   |

---

# 3、SKU物料L3层级诊断过程的推演

**核心价值：**不是让供应链老大"看SKU报表"，而是通过V3本体层把分散在ERP/WMS/SCM的原始数据，翻译成了"SKU\-仓\-批次"的三维风险画像，通过AI Agent把风险画像翻译成了"做什么、怎么做、不做的损失、试了的后果"的行动智能。

在本体\+AI加持下，在L3层级实现了：

• 从"三个品类异常"到"24个SKU\-仓实例"的精准定位

• 从"库存有点高"到"每个SKU超储率/DII/可消化天数"的原子级穿透

• 从"凭经验决策"到"清仓方案对比\+跨仓调拨仿真\+参数调整沙箱"的科学决策

• 从"事后处理"到"批次级报废预防"的前置管控——在火龙果100kg临期前启动分级清仓

## **L3层级的定位**：

L3负责SKU风险识别层，输出标准化RiskEvent JSON，不做最终仓网调拨排程（L4），也不做批次执行编排（L5）

**L3层级 负责**

• 负责：SKU级风险识别（超储/缺货/临期/异常补货/参数错配/生命周期清退）

• 负责：SKU×仓库维度的P0\-P3风险判定

• 负责：风险根因追溯（跨库存/销售/采购/预测/批次多表穿透）

**L3层级不负责**

• 不负责：仓网调拨方案细排（L4）

• 不负责：批次级执行编排（L5）

• 不负责：直接创建ERP/WMS执行单

## L3层级的输入和输出

![image-20260605170654004](C:\Users\字帅\AppData\Roaming\Typora\typora-user-images\image-20260605170654004.png)

## L3层级交互过程示例

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ZGVkMzBlOThjMGMzOTM2MDZjNmRiNzNmYzI4MjhlN2VfOTE2OGY3NDI1YTE0Y2FjNjM4OTdlYzc1NzhiY2U3NGJfSUQ6NzY0NTA5NjMxNTA0NDE3MDcyMV8xNzgwNjQxNzgyOjE3ODA3MjgxODJfVjM)

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=ZjBkMDNmMDE0NDU4ZTIwNTRmY2U0MDQwNjA0N2NhMTZfMDI2NDljM2RmY2RlYjlmZjZmZWRkODI5ZmM3NzlhMGVfSUQ6NzY0NTA5NjQ3NDE1NzYzMjcxNl8xNzgwNjQxNzgyOjE3ODA3MjgxODJfVjM)

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=YzJjNjYyOTQzYmYwNGZiMGU5YmM3MGVkNTA2Yzk5ZDBfMDRlMDY2YzRmOGNiYjA2YTE0MTBmMTMzMjhlMzJiZjFfSUQ6NzY0NTA5NjU2Njg1NjAxMDk2Ml8xNzgwNjQxNzgyOjE3ODA3MjgxODJfVjM)

## L3层级的风险分级逻辑

![image-20260605170924697](C:\Users\字帅\AppData\Roaming\Typora\typora-user-images\image-20260605170924697.png)

## L3层级的沙箱测算需求

| **场景**   | **沙箱输入**                   | **沙箱输出**            | **必要性**               |
| ---------------- | ------------------------------------ | ----------------------------- | ------------------------------ |
| What\-if 7天预测 | 当前库存\+在途PO\+FC预测\+不处理假设 | 7天后库存\+断供概率\+报废金额 | 必须：判断不处理的后果         |
| 清仓方案对比     | 不同折扣率\+历史价格弹性             | 销量/收益/损失/消化比例       | 必须：P0   SKU选择最优清仓策略 |
| 跨仓调拨仿真     | 调出仓库存\+调入仓容量\+运输成本     | 净收益\+调入后水位\+可行性    | 必须：多仓SKU判断调拨价值      |
| 参数调整影响     | 新角色/生命周期系数\+当前库存        | 新DII\+新目标\+新超储率       | 必须：参数错配SKU量化影响      |
| 在途PO拦截       | 取消/延期PO\+违约成本                | 避免损失vs违约成本对比        | 必须：在途冲击SKU判断拦截价值  |
| 多动作组合       | 调拨\+清仓\+停采\+参数调整组合       | 综合收益/风险/约束            | 必须：复杂场景综合决策         |

---

# 4、SKU\+仓：L4层级诊断过程的推演

L4的核心价值不是“只要有高仓低仓就调”，而是识别：哪些问题可以靠仓网调拨解决，哪些调拨解决不了必须回到L3清仓/停采/参数调整，或进入L5批次处置。

## **L4层级的定位**：

L4为仓间动作层，严格承接L3 输出的RiskEvent，负责SKU×仓库维度的仓间调拨优化。不重新识别SKU风险（L3已完成），不做批次效期穿透（L5负责），不直接下发ERP/WMS（Action Center负责）。

**L4层级 负责**

• 负责：SKU×仓库维度的仓间调拨优化（哪个仓高、哪个仓低、怎么调）

• 负责：调拨净收益计算（避免采购成本\+避免报废成本\+避免缺货成本\-运输成本\-操作成本\-风险成本）

• 负责：生成调拨单（ACT\_TRANSFER）和采购冻结（ACT\_STOP\_PO）

• 负责：调拨后安全检查（调出仓调出后 \> 安全库存）

• 负责：Action闭环跟踪（PENDING→APPROVED→EXECUTED→CLOSED）

**L4层级不负责**

• 不负责：SKU风险识别（L3已完成）

• 不负责：批次效期穿透（L5）

• 不负责：最终ERP/WMS执行（由Action Center下发）

## L4层级的输入和输出

![image-20260605171008561](C:\Users\字帅\AppData\Roaming\Typora\typora-user-images\image-20260605171008561.png)

## L4层级的沙箱测算需求

| **场景**     | **沙箱输入**               | **沙箱输出**               | **必要性**     |
| ------------------ | -------------------------------- | -------------------------------- | -------------------- |
| 调拨后水位模拟     | 调拨数量\+调出调入仓当前库存     | 调出后库存\+调入后库存\+是否安全 | 必须：TC2安全检查    |
| 多方案对比排序     | 多条调拨方案\(数量/源仓/目标仓\) | 净收益/时效/风险三维度排序       | 必须：选择最优方案   |
| Growth系数下调影响 | 新系数\+当前库存                 | 新MAX\+新超储率\+新DII           | 必须：MAT008参数评审 |
| 在途PO冻结影响     | 取消PO量\+当前库存               | 避免损失vs违约成本               | 必须：TC3决策        |
| 不调拨自然恶化     | 当前库存\+在途\+不处理           | 7天后超储金额增长                | 必须：判断处理紧迫性 |
| 牛肥胼调拨时效     | 不同运输方案\(8h/10h/12h\)       | 净收益对比\+断供风险             | 必须：高价值SKU优选  |

---

# 4、批次：L5层级诊断过程的推演

L5为批次效期穿透层，严格承接L4 V2\.0输出的调拨方案和停采建议，负责SKU×仓库×批次维度的效期风险穿透。L5不是独立经营层，而是L4的子视图——只有在L4判断为NeedL5Check或NonTransferable\_ExpiryTooShort时才会触发。

L5的核心使命是：回答L4无法回答的问题——“这批货到底是哪一批？还剩几天？能不能在过期前卖完？该不该先出老批次？”

L5的核心价值是“让看不见的问题变得可见”。L3和L4只能看到SKU×仓库级别的“超储”或“缺货”，但L5能穿透到每一个批次，发现“超储的其实是还有5天就过期的批次”或“缺货的仓库其实有一批老批次可以调过去”。在本体全量数据\+AI Agent的加持下，供应链老大能够：

• 看清：每一个批次的效期状态、FEFO优先级、预计消化天数

• 看全：53个批次 across 6 SKU × 4仓的全景风险地图

• 看透：不是简单的“超储/缺货”，而是“这批货什么时候会过期、过期前能不能卖完、卖不完损失多少”

• 占据先机：在风险变成问题之前就把风险消除——临期批次提前促销、老批次优先出库、过期风险批次立即冻结

## **L5层级的定位**：（验证测试agent）

批次效期穿透层，严格承接L4输出的调拨方案和停采建议，负责SKU×仓库×批次维度的效期风险穿透。L5不是独立经营层，而是L4的子视图——只有在L4判断为NeedL5Check或NonTransferable\_ExpiryTooShort时才触发。

**L5层级 负责**

• 逐批次效期穿透：生产日期、到期日、剩余效期、已消耗比例

• FEFO合规检查：老批次是否优先出库，是否存在“新批次先出、老批次积压”的违规

• 临期不可用修正：剩余效期不足最小销售周期的批次标记为不可用

• 过期风险模拟：按当前出库速度计算是否能在效期内消化完

• 效期内售完概率计算：泊松分布模型预测售完概率

• 修正数据回传L3/L4：批次级修正后可用量、预计报损量、建议促销量

**L5层级不负责**

• SKU级风险识别（L3已完成）

• 仓间调拨排程（L4负责）

• 最终促销执行（促销系统负责）

## L5触发条件

L5不是主动发起，而是由L4诊断结果触发。以下三种情况之一即触发L5批次效期穿透：

| **触发场景** | **L4判断**                                   | **SKU特征**      | **L5诊断目标**         | **优先级** |
| ------------------ | -------------------------------------------------- | ---------------------- | ---------------------------- | ---------------- |
| 场景A              | L4\_action\_status=NeedL5Check                     | 短保品（保质期≤90天） | 调拨前批次效期确认           | P0               |
| 场景B              | L4\_action\_status=NonTransferable\_ExpiryTooShort | 短保品\+临期           | 批次级清仓/促销方案          | P0               |
| 场景C              | L4有调拨方案但SKU为短保                            | 调拨涉及短保品         | 调拨批次品质确认\+FEFO优先级 | P1               |
| 场景D              | L4无风险但SKU为短保\+高DII                         | 预防性检查             | 全面批次风险扫描             | P2               |

L4向L5传递以下诊断上下文，确保L5不是孤立启动，而是L4诊断的延续：

| **L4传入项**    | **数值/内容**        | **L5用途**   | **说明**                          |
| --------------------- | -------------------------- | ------------------ | --------------------------------------- |
| parent\_diagnosis\_id | DIAG\-20250527\-L4\-001    | 建立L4→L5追溯链   | 继承L3/L4诊断链                         |
| l4\_action\_list      | 16条Action                 | 判断哪些需L5穿透   | 含ACT\_TRANSFER和ACT\_STOP\_PO          |
| l4\_sku\_scope        | 6 SKU（短保优先）          | 限定L5分析范围     | 三文鱼/火龙果/水蜜桃/柠檬/牛肉块/牛肥胼 |
| l4\_transfer\_plans   | 10条调拨方案               | 调拨前批次确认     | 逐批次效期\+FEFO优先级                  |
| l4\_warehouse\_status | 逐仓P0/P1/正常             | 确定优先穿透仓库   | P0仓库优先穿透                          |
| l4\_action\_status    | NeedL5Check等              | 确定L5诊断方向     | L4已预判需L5介入                        |
| batch\_lot\_alert     | L4读取的ds\_batch\_lot信号 | L5快速定位风险批次 | L4已初步识别风险批次                    |

## L5→L4修正回传机制

L5完成批次穿透后，向L4回传修正数据，L4据此更新调拨方案或Action建议：

| **修正项** | **内容**             | **影响**     | **示例**                           |
| ---------------- | -------------------------- | ------------------ | ---------------------------------------- |
| 修正后可用量     | 逐批次可用库存重算         | L4可调用量重算     | 某批次被TC\-01标记为不可用，可调用量减少 |
| 预计报损量/金额  | TC\-02计算的报损           | L4净收益重算       | 报损成本加入净收益公式                   |
| 建议促销量       | TC\-04触发的促销           | 替代调拨方案       | 临期批次促销比调拨更划算                 |
| FEFO违规标记     | TC\-03检测结果             | 调拨前出库顺序调整 | 老批次优先出库后再调拨                   |
| 调拨批次白名单   | FEFO优先级排序后的可调批次 | L4调拨方案细化     | 只调出FEFO靠后的新批次                   |

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=OWUyOWE3NjdlMTQ5ZjZjZGIzZGM5YzJjZWEwN2JiMzZfNGFhMjYwNmI3MTc1MWYzMDI5MTRkNWY3MmI0NTExYzVfSUQ6NzY0NTE4MTU4NDc2Njc4MjQyNV8xNzgwNjQxNzgyOjE3ODA3MjgxODJfVjM)

# 5、风险：风险回写本体 vs Agent 存储的决策

## 1、决策总原则

| **原则编号** | **原则内容**                                                                                                                                                   |
| ------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| P\-001             | **跨会话、跨用户、跨系统持续跟踪的，必须写回本体**                                                                                                             |
| P\-002             | **只用于当前解释、当前问答、临时推理的，保存在AI Agent会话上下文**                                                                                             |
| P\-003             | **产生了需要被另一个人（或另一个系统）看到的结论或动作的，必须写回**`<br>`问题：人与人、L1\~L5跨层级信息的传递，靠本体的对象来沟通？还是在AI对话间就有协作？ |
| P\-004             | **高风险必跟踪、有动作必闭环、****纯探索不污染本体**                                                                                                           |
| P\-005             | **沙箱结果不写回本体，仅存档于AI智能体的对话里？**                                                                                                             |

## 2、完整决策矩阵

| **对象类型**                           | **示例**                              | **是否写回本体**       | **原因**                                                                               | **推荐表**                                         | **生命周期状态流转**                                  |
| -------------------------------------------- | ------------------------------------------- | ---------------------------- | -------------------------------------------------------------------------------------------- | -------------------------------------------------------- | ----------------------------------------------------------- |
| **P0风险事件**                         | 白萝卜四仓P0超储、牛肉块核心缺货            | **必须写回**           | 影响经营决策，需跨会话跟踪、多人协作、Action Center联动、历史追溯                            | ds\_risk\_event                                          | New→Confirmed→InProgress→Mitigated→Closed               |
| **P1风险事件**                         | 水蜜桃三仓P1临期、羊肉卷Decline长尾         | **必须写回**           | 同P0，需持久化跟踪和闭环管理                                                                 | ds\_risk\_event                                          | New→Confirmed→InProgress→Mitigated→Closed               |
| **P2风险事件**                         | 某SKU接近警戒线、DII略超标                  | **可选写回**           | 预警性质，可在Agent内存短期跟踪；若升级为P1则必须写回                                        | ds\_risk\_event\(可选\) 或 Agent内存                     | New→Tracked→AutoClosed / Escalated→P1                    |
| **P3风险事件**                         | 接近警戒线但未超MAX                         | **不写回**             | 关注级，仅Agent内存维护，诊断会话结束自动归档                                                | Agent内存                                                | New→Tracked→Archived                                      |
| **深度探究任务（形成决策）**           | What\-if模拟形成可执行方案、参数调整测算    | **必须写回？**`<br>` | 产生了可执行方案，需被他人看到和跟踪                                                         | ds\_investigation\_task \+ ds\_simulation\_run           | Open→InProgress→Resolved→Closed                          |
| **深度探究任务（纯探索）**             | 纯探索性追问、反问质疑                      | **不写回**             | 仅为信息获取，未形成决策                                                                     | Agent日志                                                | SessionScoped                                               |
| **沙箱方案（选中方案）**               | 用户选中方案B（调拨\+清仓组合）             | **写回存档**`<br>`   | 选中的方案需执行跟踪，写入ds\_simulation\_run                                                | ds\_simulation\_run                                      | DRAFT→APPROVED→CONVERTED→Action                          |
| **沙箱方案（未选中方案）**             | 方案A、C对比后被放弃                        | **不写回**             | 仅为对比参考，不进入执行流                                                                   | Agent内存/临时文件                                       | SessionScoped→Cleaned                                      |
| **Action Recommendation**              | ACT\_TRANSFER/ACT\_STOP\_PO/ACT\_REDUCE\_PO | **必须写回**           | 需进入Action Center审批流，跨系统流转                                                        | ds\_action\_recommendation                               | GENERATED→SIMULATED→SUBMITTED→APPROVED→EXECUTED→CLOSED |
| **批次修正（ACT\_TRANSFER\_CORRECT）** | L5修正L4调拨批次                            | **必须写回**           | 修正后的调拨方案需进入审批和执行                                                             | ds\_action\_recommendation \+ ds\_batch\_lot\_correction | GENERATED→PENDING→APPLIED→CLOSED                         |
| **促销建议（ACT\_PROMO\_TASK）**       | 水蜜桃7折四仓同步促销                       | **必须写回**           | 需提交促销系统执行                                                                           | ds\_action\_recommendation                               | GENERATED→SUBMITTED→APPROVED→EXECUTED→CLOSED            |
| **用户质疑**                           | “我不认可这个结论”                        | **必须写回**           | 需记录用户反馈，触发人工复核流程                                                             | ds\_user\_feedback（新增）                               | New→Reviewing→Resolved                                    |
| **业务备注**                           | “存在供应商MOQ约束”                       | **必须写回**           | 业务上下文需持久化，影响后续诊断                                                             | ds\_user\_feedback                                       | New→Acknowledged→Applied                                  |
| **人工复核结论**                       | “确认采购计划脱节，同意清仓”              | **必须写回**           | 复核结论是决策依据，需审计追溯                                                               | ds\_user\_feedback \+ ds\_risk\_event                    | Reviewing→Confirmed→Closed                                |
| **数据质量异常**                       | SKU编码冲突、批次缺失                       | **必须写回**           | 影响诊断准确性，需跟踪修复                                                                   | ds\_master\_data\_exception（新增）                      | Detected→Reported→Fixing→Resolved                        |
| **L1 DiagnosisSummary**                | 结构性失衡\+P0\+6个风险标签                 | 不回写`<br>`               | 回写的好处：总览诊断需持久化，支撑经营会报告`<br>`不回写：在智能体对话里提取，保持灵活性， | ds\_diagnosis\_summary                                   | Draft→Published→Archived                                  |
| **L2品类DiagnosisSummary**             | 蔬菜DII=898\.3/P0                           | 不回写`<br>`               | 品类诊断是L1到下钻的桥梁`<br>`固化指标回写本体，诊断分析报告记录在智能体里                 | ds\_diagnosis\_summary                                   | Draft→Published→Archived                                  |
| **Agent对话上下文**                    | 用户追问、Agent解释、证据展示               | **不写回**             | 临时对话内容，会话结束即清理                                                                 | Agent内存/Redis                                          | SessionScoped                                               |

## 3、 P0\~P3 风险写回规则详解

诊断生成风险清单
       │
       ├── P0风险 ───────→ 立即写入 ds\_risk\_event
       │                      status=NEW
       │                      触发告警通知
       │                      必须关联Action
       │
       ├── P1风险 ───────→ 立即写入 ds\_risk\_event
       │                      status=NEW
       │                      触发关注通知
       │                      建议关联Action
       │
       ├── P2风险 ───────→ 写入Agent内存缓存
       │                      诊断会话结束时：
       │                      若未升级→自动归档
       │                      若升级为P1→写入ds\_risk\_event
       │
       └── P3风险 ───────→ 仅Agent内存
                              会话结束自动丢弃
                              不触发任何通知

## 动作： Action 写回规则详解

**必须写回本体**的对象满足任一条件：

- 需要跨会话、跨用户、跨系统持续跟踪；
- 会影响库存策略、调拨、采购、促销、报损等生产动作；
- 需要审批、审计、复盘、责任分派；
- 触发P0/P1风险，或P2风险连续出现/关联高金额/关联核心SKU；
- 会被Action Center、ERP、WMS、SCM、促销系统消费。

**只保存在AI会话上下文**的内容：

- 当前解释、口径说明、一次性追问；
- 未形成决策的探索性What\-if；
- 用户已问完且不改变诊断结论的质疑；
- 没有动作、没有风险升级、没有跨系统消费价值的临时推理。

| **Action类型**                   | **写回表**                                           | **状态流转**                                          | **审批要求**     |
| -------------------------------------- | ---------------------------------------------------------- | ----------------------------------------------------------- | ---------------------- |
| ACT\_TRANSFER（调拨）                  | ds\_action\_recommendation \+ ds\_transfer\_recommendation | GENERATED→SIMULATED→SUBMITTED→APPROVED→EXECUTED→CLOSED | 必须人工审批           |
| ACT\_STOP\_PO（冻结采购）              | ds\_action\_recommendation                                 | GENERATED→SUBMITTED→APPROVED→EXECUTED→CLOSED            | 必须人工审批           |
| ACT\_REDUCE\_PO（减采/延后）           | ds\_action\_recommendation                                 | GENERATED→SUBMITTED→APPROVED→EXECUTED→CLOSED            | 必须人工审批           |
| ACT\_TRANSFER\_CORRECT（批次修正调拨） | ds\_action\_recommendation \+ ds\_batch\_lot\_correction   | GENERATED→PENDING→APPLIED→CLOSED                         | 必须人工审批           |
| ACT\_PROMO\_TASK（促销）               | ds\_action\_recommendation`<br>`                         | GENERATED→SUBMITTED→APPROVED→EXECUTED→CLOSED            | 必须人工审批           |
| ACT\_WRITE\_OFF\_REVIEW（报损审批）    | ds\_action\_recommendation                                 | GENERATED→SUBMITTED→APPROVED→EXECUTED→CLOSED            | 必须人工审批\+财务审批 |
| ACT\_REVIEW\_LIFECYCLE（生命周期评审） | ds\_action\_investigation  深度探究认为作为一个动作类型    | OPEN→INPROGRESS→RESOLVED→CLOSED                          | 必须人工审批           |

### 写回 vs 不写回的快速判断流程

Agent完成诊断/计算/推理
       │
       ▼
该产出是否需要被另一个人看到？ ──否──→ Agent内存/日志
       │是                              （临时对话/纯探索/未选中方案）
       ▼
该产出是否需要跨会话跟踪？ ──────否──→ Agent内存（P2/P3风险）
       │是
       ▼
该产出是否产生可执行Action？ ────否──→ 写回ds\_diagnosis\_summary/ds\_risk\_event
       │是                              （诊断摘要/风险记录/用户反馈）
       ▼
写入 ds\_action\_recommendation \+ 关联 risk\_id
触发Action Center审批流

# 6、智能体： 多智能体Agent的协作架构设计

![Image](https://internal-api-drive-stream.feishu.cn/space/api/box/stream/download/authcode/?code=OWUwODFiN2UxZjM2OTI0YjAxOGIyNjY2MDU5MzE0MDBfZTM4NDdmNThjMmNhZDJiMTg5YzE3NjI0OWNjYWRhOTNfSUQ6NzY0NjI1NzU4NjIwMzY3NTU4Nl8xNzgwNjQxNzgyOjE3ODA3MjgxODJfVjM)

## Agent 智能体的定义

| **Agent名称**                  | **职责**                                                                                                                                                                                          | **输入**                                                                                                                                                                                                                                                                                | **输出**                                                                                                                                                        | **调用工具/规则**                                                                                      | **是否写回本体**                                                                                       | **与其他Agent协作关系**                                                                |
| ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------- |
| **诊断总控 Agent**             | 编排L1\~L5完整诊断流程；管理诊断会话生命周期；继承和传递上下文；控制层级边界（防止越界）；协调Agent间消息路由；处理用户指令分发                                                                         | 用户指令（“开始诊断”/“下钻L3”/“对比方案”）；各Agent诊断结果；数据质量Agent报告                                                                                                                                                                                                          | 诊断会话状态；当前层级上下文；下钻导航建议；异常告警                                                                                                                  | 流程编排引擎；上下文管理器；边界校验器                                                                       | 否：diagnosis\_summary会话记录`<br>`                                                                       | 所有Agent的调度中心；接收所有Agent输出；向用户聚合展示                                       |
| **诊断 Agent（L1层）**         | 区域仓群聚合诊断；主状态判定（Healthy/Overstock/StructuralImbalance/PerishabilityRisk/ShortageRisk）；风险标签识别；关键指标摘要；异常品类TOP N；趋势判断；证据链解释；下钻导航                         | ds\_inventory\_onhand\_rt（四仓聚合）；ds\_warehouse\_master；ds\_sku\_master；ds\_batch\_lot；ds\_replenishment\_policy；ds\_purchase\_order；ds\_sales\_order；ds\_demand\_forecast；ds\_transfer\_intransit；ds\_kpi\_timeseries                                                           | DiagnosisSummary（主状态\+风险标签\+证据链\+建议动作）；异常品类TOP3列表；L1级建议动作（Insight/Recommend/UrgentRecommend）                                           | R\-L1\-001\~007规则引擎；聚合计算服务；趋势分析服务                                                          | 是（ds\_action\_recommendation）                                                                             | 被总控Agent调度；输出传递给L2 作为输入；接收L2/L3回传更新                                    |
| **诊断 Agent（L2层）**         | 品类内部结构分析；品类DII/超额金额/周转天数计算；核心SKU缺货率统计；长尾SKU积压金额统计；衰退期SKU积压分析；品类角色与生命周期洞察；采购与预测脱节识别；跨仓调拨机会发现                                | L1传入的异常品类TOP3；ds\_inventory\_onhand\_rt（品类聚合）；ds\_sku\_master；ds\_batch\_lot；ds\_replenishment\_policy；ds\_sales\_order；ds\_purchase\_order；ds\_demand\_forecast；ds\_transfer\_intransit；ds\_kpi\_timeseries；ds\_inventory\_txn；ds\_quality\_lock                     | 品类级DiagnosisSummary；P0/P1品类风险事件；L2推荐下钻SKU列表（5个优先SKU）；品类级Action建议（参数调整）                                                              | R\-L2\-001\~008规则引擎；品类聚合计算；ABC/XYZ分析服务                                                       | 是（ds\_risk\_event, ds\_action\_recommendation）                                                            | 承接L1输出；向L3传递推荐SKU列表；接收L3 SKU级风险回传                                        |
| **诊断 Agent（L3层）**         | SKU级风险识别（七大类）；P0\~P3风险分级；双通道扫描（L2继承\+L3新增）；风险根因追溯（跨表穿透）；生成标准化RiskEvent JSON；生成Action Recommendation                                                    | L2传入的推荐SKU列表\+品类上下文；ds\_inventory\_onhand\_rt；ds\_sku\_master；ds\_batch\_lot；ds\_replenishment\_policy；ds\_sales\_order；ds\_purchase\_order；ds\_demand\_forecast；ds\_transfer\_intransit；ds\_inventory\_txn；ds\_kpi\_timeseries                                         | RiskEvent JSON（P0\~P3）；Action Recommendation（清仓/停采/参数调整）；深度探究任务；沙箱测算请求                                                                     | R\-L3\-002\~008七大类规则引擎；双通道扫描器；根因追溯引擎（跨5\+表JOIN）                                     | 是（ds\_risk\_event, ds\_action\_recommendation, ds\_investigation\_task,）                                  | 承接L2输出；向L4传递RiskEvent；向（沙箱）验证测试Agent发起What\-if请求；接收L5批次修正回传   |
| **仓间方案动作 Agent（L4层）** | 仓间调拨优化（高仓→低仓）；调拨净收益计算；生成ACT\_TRANSFER/ACT\_STOP\_PO/ACT\_REDUCE\_PO；调出后安全检查（\>安全库存）；分流判断（可调拨vs不可调拨）；组合动作设计（调拨\+停采）；Action闭环跟踪     | L3传入的RiskEvent（双通道完整承接）；ds\_inventory\_onhand\_rt；ds\_sku\_master；ds\_replenishment\_policy；ds\_purchase\_order；ds\_transfer\_intransit；ds\_warehouse\_master；ds\_batch\_lot（短保效期）；ds\_demand\_forecast                                                             | RiskEvent（仓级：WAREHOUSE\_OVERSTOCK等）；Action Recommendation（10条\+调拨/6条\+冻结）；调拨方案明细（含安全检查）；不可调拨转回L3/L5建议                           | R\-L4\-001\~009规则引擎；调拨净收益计算器；调出后安全校验器；分流判断引擎；组合动作生成器；去重机制          | 是（ds\_risk\_event, ds\_action\_recommendation, ds\_transfer\_recommendation, ds\_action\_execution\_log）  | 承接L3 RiskEvent；向L5发起批次效期穿透请求；向沙箱Agent发起调拨仿真；向Action Center提交审批 |
| **测试验证 Agent（L5层）**     | 逐批次效期穿透；FEFO合规检查；临期不可用修正；过期风险模拟；效期内售完概率计算（泊松）；修正数据回传L4（可用量/报损量/促销量）；生成ACT\_TRANSFER\_CORRECT/ACT\_PROMO\_TASK；批次级促销/报损/调拨白名单 | L4传入的调拨方案/停采建议（NeedL5Check/ExpiryTooShort）；ds\_inventory\_onhand\_rt；ds\_sku\_master；ds\_batch\_lot（核心）；ds\_inventory\_txn（FEFO检测）；ds\_warehouse\_master；ds\_replenishment\_policy；ds\_transfer\_recommendation；ds\_action\_recommendation；ds\_demand\_forecast | BatchRiskCorrection（修正可用量/预计报损/FEFO标记）；ACT\_TRANSFER\_CORRECT（批次修正调拨）；ACT\_PROMO\_TASK（批次促销）；FEFO规则更新建议；报损建议；回传L4修正数据 | R\-L5\-001\~009规则引擎；泊松售完概率计算服务；FEFO合规检测器；批次白名单/黑名单生成器；三口径售完概率计算器 | 是（ds\_risk\_event, ds\_batch\_lot\_correction, ds\_transfer\_recommendation, ds\_action\_recommendation,） | 承接L4 Action；回传修正数据给L4；L4回传给L3更新风险等级；预防性扫描独立发现                  |
| **测试验证 Agent（沙箱仿真）** | What\-if模拟（7天/14天/30天预测）；方案对比排序（净收益/时效/风险/效期）；调拨/促销/停采/参数调整组合仿真；不行动后果演示；促销力度灵敏度分析；多动作组合收益测算                                       | 沙箱请求（来自L3/L4/L5/用户）；当前库存快照（ds\_inventory\_onhand\_rt只读复制）；在途PO；需求预测；策略参数                                                                                                                                                                                  | 沙箱测算报告（JSON）；方案对比表；可视化图表；推荐结论；动作前后KPI改善表                                                                                             | 内存沙箱（\<100ms）；临时表沙箱（\<2s）；只读副本沙箱（\<5s）；库存推演引擎；收益计算器                      | 是（仅写入ds\_simulation\_run，不写生产表）                                                                  | 被L3/L4/L5/用户调用；结果返回调用方；选中方案可转换为Action                                  |
| **Action Center Agent**        | 动作审批流管理（提交→审批→驳回）；ERP/WMS执行指令下发；执行状态回执跟踪；库存水位更新验证；风险关闭校验；二次Action生成（若未解决）                                                                   | L4/L5提交的Action Recommendation；审批人操作（通过/驳回/备注）；WMS/ERP执行回执；库存水位更新事件                                                                                                                                                                                             | Action状态更新（SUBMITTED→APPROVED→EXECUTED→CLOSED）；执行回执记录；风险关闭确认；二次Action建议（如需）                                                           | Action Center已有系统API；审批流引擎；WMS/ERP接口；库存校验服务                                              | 是（ds\_action\_execution\_log, ds\_risk\_event状态更新）                                                    | 接收L4/L5的Action；对接已有Action Center系统；执行结果回写给L4/L3                            |
| **数据质量 Agent**`<br>`     | SKU编码唯一性校验（同scope内不重复）；批次数据完整性检查；需求预测可用性检查；PO同步延迟检测；字段缺失/口径不一致识别；数据降级策略触发                                                                 | ds\_sku\_master（编码校验）；ds\_batch\_lot（完整性）；ds\_demand\_forecast（可用性）；ds\_purchase\_order（同步状态）；全表字段完整性扫描                                                                                                                                                    | MasterDataException（编码冲突/批次缺失/预测不可用/PO延迟）；数据质量评分；降级建议（哪些诊断可继续/哪些需暂停）                                                       | 编码唯一性校验器；字段完整性检查器；同步延迟检测器；口径一致性比对器                                         | 是（ds\_master\_data\_exception）`<br>`                                                                    | 全链路监控；发现问题立即通知总控Agent；触发降级策略；阻止不可靠数据生成Action                |
| 证据链与解释Agent？                  | 组织证据、口径解释、用户质疑处理、置信度说明                                                                                                                                                            | 规则命中、阈值、数据来源、上下文                                                                                                                                                                                                                                                              | EvidenceCard、ExplainCard、ChallengeResponse                                                                                                                          | 解释模板、溯源链                                                                                             | 关键解释写回                                                                                                 | 被所有层调用，支撑人机协同                                                                   |

### **多智能体间的消息类型列举：**

| **消息类型**      | **发送方→接收方** | **用途**           |
| ----------------------- | ------------------------ | ------------------------ |
| DIAGNOSIS\_REQUEST      | Orchestrator→Lx         | 启动某层诊断             |
| DIAGNOSIS\_COMPLETE     | Lx→Orchestrator         | 某层诊断完成             |
| RISK\_EVENT\_HANDOFF    | L3→L4                   | 传递RiskEvent给L4        |
| BATCH\_CHECK\_REQUEST   | L4→L5                   | 请求批次效期穿透         |
| BATCH\_CORRECTION\_BACK | L5→L4                   | 回传批次修正数据         |
| RISK\_CORRECTION\_BACK  | L4→L3 / L3→L2          | 回传风险修正（更新等级） |
| SANDBOX\_REQUEST        | Lx→Sandbox              | 请求沙箱仿真             |
| SANDBOX\_RESULT         | Sandbox→Lx              | 返回沙箱结果             |
| ACTION\_SUBMIT          | L4/L5→ActionCenter      | 提交Action审批           |
| ACTION\_RECEIPT         | ActionCenter→L4/L5      | 执行回执                 |
| DATA\_QUALITY\_ALERT    | DataGuard→Orchestrator  | 数据质量告警             |
| DEGRADATION\_TRIGGER    | DataGuard→Orchestrator  | 触发降级策略             |

### **各Agent输入输出接口**

| **Agent**                  | **输入接口**                                           | **输出接口**                                                    | **关键契约**                               |
| -------------------------------- | ------------------------------------------------------------ | --------------------------------------------------------------------- | ------------------------------------------------ |
| **诊断总控路由**           | start\_diagnosis\(scope, level\)                             | diagnosis\_complete\(summary, next\_steps\)                           | 接收用户指令，调度各层Agent                      |
| **诊断L1总览**             | diagnose\_l1\(warehouse\_list, snapshot\_id\)                | l1\_summary\(diagnosis\_id, status, tags, top\_categories\)           | 输出必须包含主状态\+风险标签\+TOP3品类\+建议动作 |
| 诊断**L2品类**             | diagnose\_l2\(parent\_l1\_id, category\_list\)               | l2\_summary\(diagnosis\_id, category\_summaries, drill\_down\_skus\)  | 输出必须包含品类DII/超额/缺货率\+5个推荐下钻SKU  |
| **诊断L3 SKU风险**         | diagnose\_l3\(parent\_l2\_id, sku\_list, scan\_mode\)        | l3\_result\(risk\_events, actions, investigations\)                   | 双通道模式：L2继承SKU优先\+L3全量扫描新增        |
| **方案动作**               | diagnose\_l4\(parent\_l3\_id, risk\_events\)                 | l4\_result\(risk\_events, actions, transfer\_plans\)                  | 必须完整承接L3双通道，分流判断可调拨vs不可调拨   |
| **验证测试（L5批次效期）** | diagnose\_l5\(parent\_l4\_id, action\_list\)                 | l5\_result\(corrections, promo\_actions, fefo\_updates\)              | 必须追溯L4 action\_id，不能孤立跑批次分析        |
| **验证测试（沙箱仿真）**   | run\_simulation\(snapshot\_id, scenario\_type, assumptions\) | simulation\_result\(result\_json, comparison\_table, recommendation\) | 绝不写回生产表，只写入ds\_simulation\_run        |
| **Action Center**          | submit\_action\(action\_list\)                               | action\_receipt\(action\_id, status, wms\_response\)                  | 对接已有Action Center系统                        |
| **数据质量**               | check\_data\_quality\(scope\)                                | quality\_report\(exceptions, score, degradation\_plan\)               | 发现问题立即通知总控Agent                        |

# 7、人机交互：人机协同交互设计

## 1、人机交互原则设计

| **原则**         | **说明**                                                     |
| ---------------------- | ------------------------------------------------------------------ |
| **系统主动发现** | L1\~L5每层Agent在诊断完成后主动播报关键发现，不等待用户询问        |
| **证据链可展示** | 每个结论都可展开”数据来源→计算过程→规则命中→置信度”完整证据链 |
| **即时可测算**   | 用户追问”如果…会怎样”时，Agent秒级启动沙箱仿真                  |
| **备选方案对比** | 每个Action都提供至少2个备选方案，含收益/风险/约束对比              |
| **人工确认门槛** | P0/P1风险Action必须人工确认；涉及金额\>1万需二次确认               |
| **质疑入口开放** | 每个结论卡片提供”我不认可”按钮，触发人工复核流程                 |

## 2、Lx各层交互场景的列举

| **层级** | **场景数** | **典型场景**                           | **是否进入沙箱**      | **是否生成Action**                        | **是否需人工确认** |
| -------------- | ---------------- | -------------------------------------------- | --------------------------- | ----------------------------------------------- | ------------------------ |
| **L1**   | 3                | 主动预警、质疑主状态、建议动作确认           | 否（纯聚合诊断）            | 是（建议动作Insight/Recommend/UrgentRecommend） | UrgentRecommend需确认    |
| **L2**   | 3                | 品类结构播报、参数调整What\-if、跨仓调拨机会 | 是（参数调整What\-if）      | 是（参数调整/调拨建议）                         | P0/P1 Action需确认       |
| **L3**   | 3                | 采购追溯、批次清仓、跨仓补位确认             | 是（清仓方案对比）          | 是（清仓/调拨/停采Action）                      | P0/P1 Action需确认       |
| **L4**   | 3                | 调拨排程、高价值调拨、组合动作设计           | 是（调拨后水位/组合效果）   | 是（ACT\_TRANSFER/STOP\_PO/REDUCE\_PO）         | 必须人工审批             |
| **L5**   | 3                | 调拨批次确认、调拨改促销、分级清仓           | 是（L4原方案vs L5修正对比） | 是（ACT\_TRANSFER\_CORRECT/PROMO\_TASK）        | 必须人工审批             |

### 3、L1层级的 交互示例

#### 场景一：L1主动预警播报

| **维度**         | **内容**                                                                                                                                                                                                                        |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L1主动发现结构性失衡并推送预警                                                                                                                                                                                                        |
| **系统主动发现** | 华东仓群总库存金额9,222\.95万，超修正上限18\.2%；DII=173\.3；核心SKU牛肉块库存\<ROP；临期金额400\.19万                                                                                                                                |
| **用户追问**     | “天鹰，当前库存总体什么情况？”                                                                                                                                                                                                      |
| **Agent回答**    | “华东仓群当前主状态为**结构性失衡**，风险等级P0。不是单纯库存高，而是’非核心库存占压资金、核心SKU保供不足、短保品临期恶化’的组合问题。总库存9,222\.95万超上限18\.2%，DII=173\.3，临期400\.19万，牛肉块库存12吨\<ROP 15吨。” |
| **读取本体数据** | ds\_inventory\_onhand\_rt（四仓聚合）, ds\_warehouse\_master, ds\_sku\_master, ds\_batch\_lot, ds\_replenishment\_policy, ds\_purchase\_order, ds\_demand\_forecast, ds\_kpi\_timeseries                                              |
| **实时计算指标** | R\-L1\-001（资金型高库存）, R\-L1\-002（结构性失衡）, R\-L1\-003（短保品风险）, R\-L1\-004（核心SKU断供）                                                                                                                             |
| **是否写回**     | 是：ds\_diagnosis\_summary（主状态=StructuralImbalance, P0）; ds\_action\_recommendation（5条建议动作）                                                                                                                               |
| **建议下一步**   | 下钻L2看品类结构，或直接进入L3看牛肉块缺货，或进入L5看临期批次                                                                                                                                                                        |

#### 场景二：用户质疑主状态判断

| **维度**         | **内容**                                                                                                                                                                                                                                                                                          |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | 用户质疑”为什么是结构性失衡而不是单纯高库存”                                                                                                                                                                                                                                                          |
| **系统主动发现** | L1已判定主状态为StructuralImbalance，展示证据链                                                                                                                                                                                                                                                         |
| **用户追问**     | “为什么不是单纯高库存？我觉得就是库存下多了。”                                                                                                                                                                                                                                                        |
| **Agent回答**    | “若仅为单纯高库存，核心SKU通常也会相对充足。但当前数据同时出现三个特征：①总量高（9,222万\>上限7,800万）；②核心缺（牛肉块12吨\<ROP 15吨）；③长尾压资金（C类SKU占库存73%）。这三个特征的组合更符合结构性失衡，而非单一超储。您可点击’看原始证据’查看四仓明细，或’换个口径看’按ABC分类维度复核。” |
| **读取本体数据** | ds\_inventory\_onhand\_rt（按ABC分类聚合）, ds\_sku\_master（ABC分类）, ds\_replenishment\_policy（ROP/安全库存）                                                                                                                                                                                       |
| **实时计算指标** | ABC分类库存占比（A类15%/B类22%/C类63%）；核心SKU缺货率33\.3%；C类库存金额占比73%                                                                                                                                                                                                                        |
| **是否写回**     | 否：纯解释性对话，Agent内存维护                                                                                                                                                                                                                                                                         |
| **建议下一步**   | 可下钻L2看品类结构，或提交业务备注质疑结论                                                                                                                                                                                                                                                              |

#### 场景三：L1建议动作与用户确认

| **维度**         | **内容**                                                                                                                                                                                                                                                        |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L1输出建议动作，用户选择执行方向                                                                                                                                                                                                                                      |
| **系统主动发现** | L1生成5条建议动作：暂停水果采购复核（UrgentRecommend）、优先处理水果临期批次（UrgentRecommend）、核查牛肉块跨仓补位（UrgentRecommend）、复盘肉类预算配置（Recommend）、检查蔬菜协同策略（Recommend）                                                                  |
| **用户追问**     | “暂停水果采购能避免多少损失？”                                                                                                                                                                                                                                      |
| **Agent回答**    | “水果品类未来7天需求预测下调15%，但仍有5笔在途采购合计约196万预计3\~5天内到货。若不暂停，新增到货将与23个已临期批次（约188万）叠加，预计7天内临期金额升至约680万。暂停可避免约196万新增冲击。需确认是否存在节庆锁货/门店指定需求。是否生成暂停采购Action提交审批？” |
| **读取本体数据** | ds\_purchase\_order（水果品类5笔在途PO）, ds\_demand\_forecast（水果D7/D14预测）, ds\_batch\_lot（水果23个临期批次）                                                                                                                                                  |
| **实时计算指标** | 在途PO金额196万；未来7天预测下调15%；23批次临期188万；7天后预计临期680万；暂停可避免损失=196万                                                                                                                                                                        |
| **是否写回**     | 是：ds\_action\_recommendation（暂停水果采购Action，UrgentRecommend级别）                                                                                                                                                                                             |
| **建议下一步**   | 进入Action Center审批，或下钻L2看水果品类结构                                                                                                                                                                                                                         |

### 4、L2层级的 交互示例

#### 场景一：L2主动播报品类结构

| **维度**         | **内容**                                                                                                                                                                                                                                                                               |
| ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L2进入后主动播报三大异常品类结构                                                                                                                                                                                                                                                             |
| **系统主动发现** | 蔬菜DII=898\.3（P0），水果DII=587\.9（P1），肉类DII=152\.8（P1）。蔬菜超额47\.6万占L1 13\.09%，水果超额40\.1万占11\.02%，肉类超额17\.0万占4\.67%                                                                                                                                             |
| **用户追问**     | “肉类总体49万库存，L1说牛肉块缺货。你给我讲讲——肉类内部到底是核心SKU积压，还是长尾SKU在压资金？”                                                                                                                                                                                         |
| **Agent回答**    | “肉类品类DII=152\.8，处于超储警告区间。关键发现：核心SKU缺货率33\.3%（牛肉块库存492\<安全库存497，缺口5吨）；长尾SKU积压203,003元，占品类超额的119\.3%——超额完全由长尾导致；衰退期羊肉卷积压139,845元，周转158\.8天。结论：肉类不是全面超储，而是’核心缺货\+长尾压资金’的结构性失衡。” |
| **读取本体数据** | ds\_inventory\_onhand\_rt（肉类6个SKU×4仓）, ds\_sku\_master（肉类SKU ABC/生命周期）, ds\_replenishment\_policy（肉类策略）, ds\_sales\_order（肉类近30天销售）                                                                                                                             |
| **实时计算指标** | 肉类实际周转10\.1天；修正目标6\.61天；核心缺货率33\.3%；长尾积压203,003元；衰退期积压139,845元                                                                                                                                                                                               |
| **是否写回**     | 是：ds\_diagnosis\_summary（肉类品类诊断）; ds\_risk\_event（P0牛肉块缺货, P1羊肉卷Decline）                                                                                                                                                                                                 |
| **建议下一步**   | 下钻L3看牛肉块跨仓补位，或下钻L3看羊肉卷清仓方案                                                                                                                                                                                                                                             |

#### 场景二：L2参数调整What\-if

| **维度**         | **内容**                                                                                                                                                                                                                                                                                                      |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | 用户询问参数调整影响                                                                                                                                                                                                                                                                                                |
| **系统主动发现** | L2发现羊肉卷Decline期仍享受Star品类1\.3倍容忍度，胡萝卜Decline期生命周期系数仍为1\.0（应为0\.7）                                                                                                                                                                                                                    |
| **用户追问**     | “如果我把羊肉卷角色从Star改成Divest，库存策略会怎么变？”                                                                                                                                                                                                                                                          |
| **Agent回答**    | “【沙箱测算结果】羊肉卷角色Star→Divest（系数1\.3→0\.6）：修正目标天数从6\.61天降至3\.57天；最大库存从2,534,134元降至1,170,000元；当前DII从2,637变为4,791（更严重，因为容忍度降低）；触发更严格采购管控。建议立即执行：①更新POL\_ROLE\_COEFF=0\.6；②冻结在途PO 12吨；③启动促销清仓。是否生成参数调整Action？” |
| **读取本体数据** | ds\_replenishment\_policy（羊肉卷当前策略）, ds\_inventory\_onhand\_rt（羊肉卷四仓库存）, ds\_purchase\_order（羊肉卷在途PO）                                                                                                                                                                                       |
| **实时计算指标** | 新修正目标=3\.57天；新MAX=117万；新DII=4,791；避免未来超储约136万                                                                                                                                                                                                                                                   |
| **是否写回**     | 是：ds\_simulation\_run（沙箱记录）; ds\_action\_recommendation（参数调整Action）                                                                                                                                                                                                                                   |
| **建议下一步**   | 进入沙箱看完整对比，或提交参数调整Action审批                                                                                                                                                                                                                                                                        |

#### 场景三：L2跨仓调拨机会发现

| **维度**         | **内容**                                                                                                                                                                                                                                              |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L2主动发现跨仓调拨机会                                                                                                                                                                                                                                      |
| **系统主动发现** | L2跨四仓聚合计算发现：牛肉块SH001缺口5吨，NJ001冗余30吨，HZ001冗余20吨；菠菜SH001缺口3吨，HZ001冗余8吨                                                                                                                                                      |
| **用户追问**     | “牛肉块调拨来得及吗？哪个仓调最快？”                                                                                                                                                                                                                      |
| **Agent回答**    | “NJ001→SH001调拨5吨，运输时效8小时，调拨成本150元，净收益3,350元（避免断供损失3,500元\-运输150元）。调出后NJ001库存仍高于安全库存。HZ001→SH001备选方案：时效12小时，净收益3,300元。推荐NJ001→SH001（更快）。是否生成调拨单TO\-20250524\-001提交审批？” |
| **读取本体数据** | ds\_inventory\_onhand\_rt（牛肉块四仓）, ds\_transfer\_intransit（NJ001→SH001调拨成本/时效）, ds\_replenishment\_policy（安全库存）                                                                                                                        |
| **实时计算指标** | NJ001→SH001：净收益3,350元，调出后安全校验通过；HZ001→SH001：净收益3,300元                                                                                                                                                                                |
| **是否写回**     | 是：ds\_action\_recommendation（调拨Action）; ds\_transfer\_recommendation（调拨方案明细）                                                                                                                                                                  |
| **建议下一步**   | 提交L4做完整调拨排程，或直接进入Action Center审批                                                                                                                                                                                                           |

### 5、L3 层交互示例

#### 场景一：L3白萝卜采购追溯

| **维度**         | **内容**                                                                                                                                                                                                                                  |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L3对L2指定SKU（白萝卜）执行深度诊断                                                                                                                                                                                                             |
| **系统主动发现** | 白萝卜MAT\-VC\-006四仓全部P0，SH001 DII=30,000\+，是修正目标的3万倍                                                                                                                                                                             |
| **用户追问**     | “天鹰，L2说白萝卜周转628天是最大资金黑洞。你给我讲讲，是采购下多了还是卖不动了？”                                                                                                                                                             |
| **Agent回答**    | “白萝卜是C类\+Z类（需求波动大）SKU，采购按历史月均下了45吨（3笔PO），但实际销售仅2\.9吨——42吨沉淀在库。根因：采购计划与实际销售脱节。但需注意：是否存在供应商MOQ、活动锁量、集团集采协议？【置信度：中高】是否查看采购订单与预测偏差明细？” |
| **读取本体数据** | ds\_inventory\_onhand\_rt（白萝卜四仓23,600kg）, ds\_sales\_order（近30天销售2\.9吨）, ds\_purchase\_order（3笔PO合计45吨）, ds\_sku\_master（ABC=C, XYZ=Z）, ds\_demand\_forecast（未来7天下调10%）                                            |
| **实时计算指标** | 超储率SH001 292%；周转天数628天；DII 30,000\+；采购/销售比15\.5倍                                                                                                                                                                               |
| **是否写回**     | 是：ds\_risk\_event（白萝卜四仓P0, R\-L3\-002/005/006）; ds\_action\_recommendation（清仓方案）                                                                                                                                                 |
| **建议下一步**   | 进入沙箱模拟清仓方案，或提交业务备注确认根因                                                                                                                                                                                                    |

#### 场景二：L3水蜜桃批次清仓

| **维度**         | **内容**                                                                                                                                                                                                                                                                                            |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L3发现水蜜桃临期风险，用户追问批次处置                                                                                                                                                                                                                                                                    |
| **系统主动发现** | 水蜜桃MAT\-FR\-006四仓全部P0，23个批次中11个已临期，效期内售完概率仅0\.15                                                                                                                                                                                                                                 |
| **用户追问**     | “水蜜桃23个批次，哪些能清仓、哪些只能报损？”                                                                                                                                                                                                                                                            |
| **Agent回答**    | “基于ds\_batch\_lot批次级分析：批次1\-5（280kg, \>80%效期）正常销售；批次6\-12（500kg, 50\-80%效期）9折促销；批次13\-18（300kg, 20\-50%效期）7折清仓限时3天；批次19\-23（100kg, \<20%效期）立即报损/捐赠。另发现：近30天FEFO合规率仅69%，31%未按先到期先出——这是作业违规，建议同步启动FEFO流程整改。” |
| **读取本体数据** | ds\_batch\_lot（水蜜桃23个批次效期/数量/状态）, ds\_inventory\_txn（近30天FEFO合规率69%）, ds\_purchase\_order（PO\-20250510过量采购96吨）                                                                                                                                                                |
| **实时计算指标** | 11批次临期；售完概率0\.15；预计报废85%；FEFO违规率31%；四仓超额187,477元                                                                                                                                                                                                                                  |
| **是否写回**     | 是：ds\_risk\_event（水蜜桃P0临期, R\-L3\-004）; ds\_action\_recommendation（4组批次处置Action \+ FEFO整改工单）                                                                                                                                                                                          |
| **建议下一步**   | 进入L5做批次效期穿透，或提交批次处置Action审批                                                                                                                                                                                                                                                            |

#### 场景三：L3牛肉块跨仓补位确认

| **维度**         | **内容**                                                                                                                                                                                                                                                       |
| ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L3核心SKU缺货，用户确认调拨方案                                                                                                                                                                                                                                      |
| **系统主动发现** | 牛肉块MAT\-ME\-003 SH001库存位置12吨\<ROP 15吨（P0缺货），但\>安全库存8吨                                                                                                                                                                                            |
| **用户追问**     | “L2说牛肉块缺货5吨，现在L3看完给我个准话——调拨来得及吗？”                                                                                                                                                                                                        |
| **Agent回答**    | “牛肉块P0缺货（12吨\<ROP 15吨），但3天内不会断供（12吨\>安全库存8吨，未来3天需求9吨）。推荐NJ001→SH001调拨5吨，8小时完成，净收益3,350元。调拨后库存17吨\>ROP，缺货风险消除。备选HZ001→SH001（12小时，净收益3,300元）。是否生成调拨Action提交Action Center审批？” |
| **读取本体数据** | ds\_inventory\_onhand\_rt（牛肉块四仓）, ds\_replenishment\_policy（ROP=15, SS=8）, ds\_demand\_forecast（未来3天需求9吨）, ds\_transfer\_intransit（调拨净收益/时效）                                                                                               |
| **实时计算指标** | 缺口量=3吨（ROP\-库存位置）；调拨5吨覆盖缺口；NJ001调出后仍\>安全库存；净收益3,350元                                                                                                                                                                                 |
| **是否写回**     | 是：ds\_risk\_event（牛肉块P0缺货, R\-L3\-003）; ds\_action\_recommendation（调拨Action）                                                                                                                                                                            |
| **建议下一步**   | 进入L4做完整调拨排程（含四仓均衡），或直接提交审批                                                                                                                                                                                                                   |

### 6、 L4 层的交互示例

#### 场景一：L4牛肉块跨仓补位排程

| **维度**         | **内容**                                                                                                                                                                                                                                 |
| ---------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L4承接L3牛肉块缺货RiskEvent，执行调拨排程                                                                                                                                                                                                      |
| **系统主动发现** | SH001/NJ001缺货，HZ001/SZ001超储，存在明确调拨对应关系                                                                                                                                                                                         |
| **用户追问**     | “牛肉块调拨具体怎么排？调出仓安全吗？”                                                                                                                                                                                                       |
| **Agent回答**    | “L4调拨排程结果：①HZ001→SH001 150kg，净收益3,200元，调出后HZ001 450kg\>安全库存80kg ✓；②SZ001→NJ001 100kg，净收益3,650元，调出后SZ001 440kg\>安全库存70kg ✓。两条调拨均通过调出后安全检查。预计8\~12小时内完成补位，总净收益6,850元。” |
| **读取本体数据** | ds\_inventory\_onhand\_rt（牛肉块四仓明细）, ds\_replenishment\_policy（四仓安全库存）, ds\_transfer\_intransit（调拨成本/时效）, ds\_demand\_forecast（调入仓D7需求）                                                                         |
| **实时计算指标** | R\-L4\-001可调用量（HZ001 250kg, SZ001 270kg）；R\-L4\-002缺口量（SH001 65kg, NJ001 35kg）；R\-L4\-004净收益（6,850元）；R\-L4\-005调出后安全检查（均通过）                                                                                    |
| **是否写回**     | 是：ds\_action\_recommendation（2条ACT\_TRANSFER）; ds\_transfer\_recommendation（调拨方案明细）                                                                                                                                               |
| **建议下一步**   | 进入沙箱模拟调拨后水位，或提交Action Center审批                                                                                                                                                                                                |

#### 场景二：L4牛肥胼高价值调拨

| **维度**         | **内容**                                                                                                                                                                                                                                                   |
| ---------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L4发现牛肥胼高价值调拨机会                                                                                                                                                                                                                                       |
| **系统主动发现** | 牛肥胼MAT\-ME\-006 SH001/NJ001超储，HZ001/SZ001低水位，单价52元/kg为全SKU最高                                                                                                                                                                                    |
| **用户追问**     | “牛肥胼为什么优先调？不调会怎样？”                                                                                                                                                                                                                             |
| **Agent回答**    | “牛肥胼单价52元/kg为11个SKU中最高，2条调拨净收益18,512元占全部调拨88\.5%。方案：SH001→HZ001 100kg（净收益9,264元），NJ001→HZ001 100kg（净收益9,247元）。不调拨后果：HZ001维持35kg低水位，7天内可能跌破安全库存触发P0缺货，缺货成本约9,264元。建议优先执行。” |
| **读取本体数据** | ds\_inventory\_onhand\_rt（牛肥胼四仓）, ds\_sku\_cost（单价52元/kg）, ds\_transfer\_intransit（调拨成本）, ds\_replenishment\_policy（安全库存/目标库存）                                                                                                       |
| **实时计算指标** | 可调用量SH001 1,050kg, NJ001 720kg；缺口量HZ001 265kg；净收益18,512元；不调拨7天后HZ001缺货概率\>80%                                                                                                                                                             |
| **是否写回**     | 是：ds\_action\_recommendation（2条ACT\_TRANSFER, P0紧急）; ds\_risk\_event（HZ001缺货风险预警）                                                                                                                                                                 |
| **建议下一步**   | 进入L5做调拨前批次效期确认，或紧急提交审批                                                                                                                                                                                                                       |

#### 场景三：L4大白菜组合动作

| **维度**         | **内容**                                                                                                                                                                                                                                                                                                   |
| ---------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L4大白菜四向调拨\+PO冻结组合动作                                                                                                                                                                                                                                                                                 |
| **系统主动发现** | 大白菜MAT\-VC\-008三仓P0\+一仓P1，四仓间存在高仓→低仓对应关系                                                                                                                                                                                                                                                   |
| **用户追问**     | “大白菜如果只调拨不冻PO，会怎样？”                                                                                                                                                                                                                                                                             |
| **Agent回答**    | “【沙箱模拟】只调拨不冻PO：调拨后低仓（HZ001/SZ001）补进库存，但后续PO继续到货，低仓7天内重新变高仓，超储反弹。推荐组合动作：4条ACT\_TRANSFER（SH001→HZ001 200kg, SH001→SZ001 120kg, NJ001→HZ001 80kg, NJ001→SZ001 40kg）\+ 2条ACT\_STOP\_PO（冻结HZ001 80kg, SZ001 50kg）。组合净收益2,400元\+避免反弹。” |
| **读取本体数据** | ds\_inventory\_onhand\_rt（大白菜四仓）, ds\_purchase\_order（HZ001/SZ001在途PO）, ds\_replenishment\_policy（四仓目标/MAX）, ds\_transfer\_intransit（四向调拨成本）                                                                                                                                            |
| **实时计算指标** | 4条调拨净收益2,400元；冻结PO避免金额1,820元；组合总收益4,220元；调拨后四仓超储从3,200元降至800元                                                                                                                                                                                                                 |
| **是否写回**     | 是：ds\_action\_recommendation（4条TRANSFER\+2条STOP\_PO, 组合A）; ds\_transfer\_recommendation（去重后明细）                                                                                                                                                                                                    |
| **建议下一步**   | 沙箱验证组合动作效果，或提交Action Center审批                                                                                                                                                                                                                                                                    |

### 7、 L5 层交互示例

#### 场景一：L5牛肥胼调拨前批次确认

| **维度**         | **内容**                                                                                                                                                                                                                                                                                                                                  |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L5对L4牛肥胼调拨做批次效期穿透                                                                                                                                                                                                                                                                                                                  |
| **系统主动发现** | L4建议SH001→HZ001调拨100kg，未指定批次。L5发现SH001有2个批次                                                                                                                                                                                                                                                                                   |
| **用户追问**     | “牛肥胼从SH001调100kg，具体调哪一批？”                                                                                                                                                                                                                                                                                                        |
| **Agent回答**    | “L5批次穿透结果：SH001有2个批次——BATCH10081（2025\-03\-10入库，FEFO=1最老，1,500kg，剩余79天）和BATCH20082（2025\-05\-20入库，FEFO=2较新，1,350kg，剩余18天）。FEFO合规要求：老批次优先本地出库。因此指定从BATCH20082（较新批次）调出100kg，保留BATCH10081（最老批次）在SH001优先FEFO出库。修正后净收益不变（9,264元），但FEFO合规性提升。” |
| **读取本体数据** | ds\_batch\_lot（SH001牛肥胼2个批次）, ds\_inventory\_txn（出库流水FEFO检测）, ds\_sku\_master（保质期90天）                                                                                                                                                                                                                                     |
| **实时计算指标** | BATCH10081：售完概率92\.5%，FEFO=1；BATCH20082：售完概率88\.3%，FEFO=2；TC\-03 FEFO合规；白名单=\[BATCH20082\]，黑名单=\[BATCH10081\]                                                                                                                                                                                                           |
| **是否写回**     | 是：ds\_batch\_lot\_correction（批次修正）; ds\_action\_recommendation（ACT\_TRANSFER\_CORRECT）; ds\_transfer\_recommendation（更新批次白名单）                                                                                                                                                                                                |
| **建议下一步**   | 提交修正后调拨审批，或查看其他SKU批次确认                                                                                                                                                                                                                                                                                                       |

#### 场景二：L5水蜜桃从调拨改促销

| **维度**         | **内容**                                                                                                                                                                                                                                                                                        |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L5穿透后发现水蜜桃不适合调拨，改为全渠道促销                                                                                                                                                                                                                                                          |
| **系统主动发现** | L4判断水蜜桃NeedL5Check，等待L5确认。L5穿透后发现四仓6个批次全部售完概率\<50%                                                                                                                                                                                                                         |
| **用户追问**     | “水蜜桃L4说要调拨，L5看完怎么说？”                                                                                                                                                                                                                                                                  |
| **Agent回答**    | “L5关键发现：四仓6个批次全部TC\-04触发（售完概率\<50%）。SH001预计报损230kg，NJ001 250kg，HZ001 99kg，SZ001 102kg，合计681kg/约13,620元。不建议仓间调拨——效期短（最长14天）、调拨成本高、调入仓也消化不完。建议**四仓同步7折促销**，预计可减少报损60%（从681kg降至272kg），挽回约8,172元。” |
| **读取本体数据** | ds\_batch\_lot（水蜜桃四仓6个批次）, ds\_inventory\_txn（出库流水）, ds\_demand\_forecast（四仓D7/D14需求）                                                                                                                                                                                           |
| **实时计算指标** | 6批次售完概率12\.3%\~28\.3%（均\<50%）；预计报损681kg；促销后预计报损272kg；挽回8,172元；操作成本\+2,200元；净挽回5,972元                                                                                                                                                                             |
| **是否写回**     | 是：ds\_action\_recommendation（4条ACT\_PROMO\_TASK, 7折）; ds\_risk\_event（取消原调拨风险，新增促销Action风险）; ds\_batch\_lot\_correction（临期批次修正）                                                                                                                                         |
| **建议下一步**   | 沙箱验证促销效果，或提交促销系统执行                                                                                                                                                                                                                                                                  |

#### 场景三：L5火龙果分级清仓

| **维度**         | **内容**                                                                                                                                                                                                                                                                                                        |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **场景名称**     | L5对火龙果SH001临期批次做分级清仓                                                                                                                                                                                                                                                                                     |
| **系统主动发现** | L4判断火龙果SH001效期不足不可调，转L5批次处置。SH001有3个批次                                                                                                                                                                                                                                                         |
| **用户追问**     | “火龙果SH001三个批次怎么处置最划算？”                                                                                                                                                                                                                                                                               |
| **Agent回答**    | “L5分级清仓建议：BATCH10061（FEFO=1最老，150kg，售完概率8\.2%）→**5折清仓**；BATCH20062（FEFO=2，90kg可用，售完概率25\.4%）→**7折促销**；BATCH25063（FEFO=3最新，80kg，售完概率38\.7%）→**9折促销**。对比：不分级直接报损=320kg全损；全渠道7折=报损140kg；L5分级=报损60kg。**推荐分级清仓，最大化回收。**” |
| **读取本体数据** | ds\_batch\_lot（火龙果SH001 3个批次）, ds\_inventory\_txn（出库流水）, ds\_demand\_forecast（SH001 D7需求）                                                                                                                                                                                                           |
| **实时计算指标** | 3批次售完概率8\.2%/25\.4%/38\.7%；预计报损不分级320kg/分级60kg；5折清仓预计出清120kg/7折出清65kg/9折出清55kg                                                                                                                                                                                                          |
| **是否写回**     | 是：ds\_action\_recommendation（3条ACT\_PROMO\_TASK, 5/7/9折分级）; ds\_batch\_lot\_correction（批次分级标记）                                                                                                                                                                                                        |
| **建议下一步**   | 提交促销系统执行，或沙箱验证分级效果                                                                                                                                                                                                                                                                                  |

# 价值体现：“本体\+AI\+人机协同”价值体现

### 1、 看得清——从报表数字到经营语义

| **传统报表**        | **天鹰L1\~L5**                                 |
| ------------------------- | ---------------------------------------------------- |
| “华东仓群库存9,222万”   | “结构性失衡：非核心占压\+核心缺货\+短保恶化”       |
| “肉类库存49万，DII=152” | “核心缺货率33\.3%\+长尾积压20\.3万\+Decline期14万” |
| “水果临期400万”         | “23个批次11个已临期，水蜜桃85%将报废，FEFO违规31%” |

### 2、 看得全——从单点视角到全景地图

| **维度** | **传统方式** | **天鹰方式**                   |
| -------------- | ------------------ | ------------------------------------ |
| 空间           | 单仓视角           | 四仓聚合\+仓间调拨优化               |
| 品类           | 品类总额           | 品类结构\+ABC/XYZ\+生命周期          |
| SKU            | SKU库存量          | SKU×仓×批次的360°风险画像         |
| 时间           | 当前快照           | 当前\+预测7/14/30天\+历史4周趋势     |
| 动作           | 人工决策           | AI生成\+沙箱验证\+人工审批\+闭环跟踪 |

### 3、看得透——从表面现象到根因穿透

| **表面现象** | **天鹰根因穿透**                           | **穿透路径** |
| ------------------ | ------------------------------------------------ | ------------------ |
| 白萝卜周转628天    | C类\+Z类需求波动大，采购45吨vs销售2\.9吨         | L3跨5张表JOIN      |
| 水蜜桃85%报废      | Decline期\+保质期7天\+采购过量\+FEFO违规四重叠加 | L3→L5跨7张表穿透  |
| 牛肉块缺货5吨      | 预算73%投向C类SKU，核心保供被挤占                | L1→L2跨采购预算表 |
| 羊肉卷积压14万     | Decline期仍享受Star系数1\.3，参数滞后2\-4周      | L2→L3策略错配检测 |

### 4、在风险变成损失前行动

传统模式：发现问题 → 人工分析\(2\-3天\) → 决策会议\(1\-2天\) → 执行\(1\-3天\) = 5\-8天
天鹰模式：AI自动发现 → 秒级诊断 → 沙箱验证 → 人工确认 → 自动下发 = 小时级

风险消除时间：从"5\-8天后可能已经报废/断供" → "当天发现当天处理"

| **风险类型** | **传统处理时效** | **天鹰处理时效** | **避免损失示例**       |
| ------------------ | ---------------------- | ---------------------- | ---------------------------- |
| 核心SKU缺货        | 1\-3天发现             | 实时发现\+8小时调拨    | 牛肉块避免断供损失3,500元/天 |
| 短保品临期         | 1\-2天发现             | 实时发现\+当天促销     | 水蜜桃避免报废13,620元       |
| 四仓全高超储       | 3\-5天发现             | 实时发现\+当天停采     | 土豆避免在途1,150kg加剧超储  |
| FEFO违规           | 周度盘点发现           | 实时检测\+批次修正     | 火龙果避免30kg报损           |
| 参数错配           | 月度评审发现           | 实时扫描\+即时调整     | 羊肉卷避免继续享受Star容忍度 |

# 库存诊断的样例数据

[库存诊断推演样例数据](https://fxfl684lngi.feishu.cn/base/IHhgbkOvOauGj3s6n2GcpEX5ncf?table=tblBfPKcmbEje5bH&view=vewCRVSq74)

# 拓展方向一：向牛肉大宗采购

## 工作量节约估算

1按总体阶段估算

如果用人天粗略估算：

这里的估算前提是：现有天鹰产品已经具备 L1\~L5 库存诊断、风险写回、Action Center、沙箱、批次效期、PO/库存/预测/销售数据接入等能力。现有 L2 技术架构已经有“本体只读数据层、Agent计算层、诊断输出写回层”的 Read/Compute/Write 分工；L3 已经有标准化 RiskEvent、Action建议、深度探究任务和沙箱记录；L4/L5 已经支持调拨、采购冻结、批次效期、FEFO、售完概率等规则能力。

---

## 哪些工作可以大量复用？

---

## 哪些工作仍然需要新增？

牛肉大宗采购不是普通库存诊断，它的核心难点在“外部市场 \+ 规格替代 \+ 合同策略 \+ 采购时机”。这些是现有库存本体没有完整覆盖的。

牛肉案例本身也明确提出了宏观因子、牛周期、价格行情、菜品 BOM、规格替代、库存穿透、策略参数、采购时机、供应商合同、监控预警和反馈学习等本体对象。

## 4、基于现有天鹰扩展的优势

### 最大优势：采购决策不是孤立建议，而是直接连接库存事实

从 0 做采购决策本体，最大问题是很容易做成“采购策略咨询工具”：能讲道理，但无法实时知道仓里有多少、批次效期怎样、PO是否在途、调拨是否可行。

基于天鹰现有产品，牛肉采购策略可以直接连接：

```Plain
菜品需求 → SKU/规格 → 在库 → 批次 → 在途PO → 安全库存/战略储备 → 风险 → Action → 回执
```

这会让采购决策从“建议”变成“可执行闭环”。

### 风险、Action、沙箱机制已经存在

现有 L2/L3/L4 已经明确风险写回、Action建议、沙箱记录、P0/P1持久化等机制。对牛肉采购来说，可以直接把：

```Plain
价格暴涨风险
关税政策风险
国产替代失败风险
供应商交期风险
战略储备不足风险
锁价长单机会
```

映射成 `RiskEvent`、`Recommendation`、`Action`、`SimulationResult`，而不用重新设计一套状态机。

### 更容易体现“本体\+AI\+人机协同”的产品价值

采购总监不是只要看一个价格预测，而是要回答：

```Plain
为什么现在买？
为什么买国产？
为什么锁澳牛长单？
为什么不一次性买50吨？
如果价格跌破38怎么办？
如果国产品质波动怎么办？
```

现有天鹰已经有“结论\-证据\-置信度\-质疑入口\-Action”的交互范式，可以直接复用到采购决策。

---

## 拓展动作

### 原有 Action Center 需要从“库存动作”升级成“采购动作”

现有 Action 更偏调拨、停采、减采、促销、报损。牛肉采购需要新增：

```Plain
生成采购单草稿
生成锁价长单
生成供应商谈判要点
生成价格预警
生成合同条款复核
生成战略储备参数变更
生成追加采购建议
```

也就是说，Action Center 可以复用状态机和审批流，但动作类型、目标系统、字段结构都要扩展。

### 沙箱评分模型需要重做

库存沙箱关注：

```Plain
调拨后水位
停采后库存变化
促销后报损减少
参数调整后DII变化
```

牛肉采购沙箱要关注：

```Plain
采购总成本
价格风险敞口
关税风险敞口
国产替代率
库存资金占用
Q3/Q4服务水平
锁价长单收益
供应商违约风险
```

所以沙箱引擎可复用，但评分模型和约束条件需要重新建。

---

# 拓展方向二：向供应链计划

在现有天鹰本体产品上做“餐饮连锁供应链计划本体”，相比从 0 到 1 重新开发一套供应链运营计划本体，**整体工作量预计可节约 50%～65%**。

如果先做 MVP，也就是“门店需求预估 → 仓库需求汇总 → 净需求 → 调拨/采购建议 → Action闭环”，节约可以达到 **60%～75%**。如果要完整覆盖 DRP、MRP、MPS、供应商份额、MOQ、送货日历、工厂产能、计划版本、计划执行度学习等能力，节约会下降到 **40%～55%**。

原因是：供应链计划与现有天鹰库存本体高度相邻。天鹰已经有 SKU、仓库、库存、批次、销售、PO、需求预测、补货策略、调拨、RiskEvent、Action Center、沙箱和证据链等底座；餐饮连锁计划新增的重点是**门店需求、计划版本、净需求、DRP/MRP、计划消息、供应商约束和计划学习**。

---

## 工作量节约测算

### 1\.1 总体节约区间

### 1\.2 按人天粗估

这个估算的前提是：天鹰现有 L1\~L5、库存事实层、PO/在途、批次效期、调拨、风险写回、Action Center 和沙箱机制已经可用。现有技术架构里已经有 `ds_sales_order`、`ds_purchase_order`、`ds_demand_forecast`、`ds_transfer_intransit`、`ds_kpi_timeseries`、`ds_inventory_txn`、`ds_quality_lock` 等辅助表，并且已经支持品类周转、DII、超额金额、核心SKU缺货率、调拨净收益、What\-if模拟、效期内售完概率等计算。

---

## 哪些工作量可以节约最多

L3 已经能把库存、销售、采购、SKU、需求预测串联起来，判断“采购计划与实际销售脱节”，并给出置信度和人工复核入口；L2 也已经能识别“采购计划与需求预测系统性脱节”和“参数管理制度性滞后”。这些能力在供应链计划本体中可以直接变成计划异常识别、计划复核和参数优化能力。

---

## 哪些仍然需要新增，节约有限

供应链计划本体真正新增的是“计划生成能力”，不是“库存诊断能力”。这些模块复用度较低。

---

## 为什么基于天鹰扩展比从0开发更划算

### 4\.1 最大优势：计划结果能直接落到库存、批次和执行

从 0 做计划本体，最容易做成“计划计算器”：能算需求、能生成建议，但无法解释库存为什么不准、批次是否可用、PO是否在途、调拨是否安全、效期是否会报损。

基于天鹰扩展，计划链路可以直接打通：

```Plain
门店需求 → 仓库需求 → 净需求 → 调拨/采购/生产计划
→ 库存位置 → 批次效期 → RiskEvent → Action Center → 执行回执
```

L4 已经明确不是“有高仓低仓就调”，而是要检查可调用量、缺口量、短保效期、调入仓需求预测、调拨净收益、调出后安全库存，再生成 Action Recommendation。这个能力对于 DRP 调拨计划非常关键。

### 4\.2 已有“风险闭环”能力，计划异常可直接接入

供应链计划系统最怕生成一堆计划消息后没人处理。天鹰已有 RiskEvent 和 Action Center，能把计划异常变成可追踪对象。

例如：

L3 文档已经明确 P0/P1 风险写回 `ds_risk_event`，P2/P3 更新风险等级字段，并将 Action 建议写入动作推荐表；这套机制可直接承接供应链计划异常和计划动作。

### 4\.3 已有沙箱基础，可扩展为计划方案比选

现有天鹰已经支持 What\-if 模拟和方案对比，例如“不处理会怎样”“调拨\+清仓方案对比”等；这可以扩展为：

```Plain
方案A：全外采
方案B：总仓调拨优先
方案C：工厂生产 + 分仓补货
方案D：削峰分批到货
```

L2 示例中已经有秒级 What\-if 模拟、三方案对比、用户选择方案后生成 Action 清单的交互，这套模式可以迁移到供应链计划沙箱。

---
