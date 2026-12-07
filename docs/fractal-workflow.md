# 分形工作流：解释现状，保留差异

以虚构的图书角为例：代码今天给所有借阅单七天，馆员希望预约书只借三天。派人复现旧系统时，答案是七天；改借期时，两句话都要看。

## 写在什么地方

- `canon/` 写能预测当前代码的模型。按目录逐层展开，每页一个稳定 ID；子目录的 `INDEX.md` 是这一枝的入口。上级只说自己向外保证什么，不展开子节点的步骤。旧窝的 `### [ID]` 原子仍可用。
- `open/` 写现状与所需行为的差异、可推翻现有前提的方案或疑似缺陷。可以按节点挂卡，也可以暂不关联。卡写清**现在怎样、希望怎样、依据是什么、还缺什么决定**。有业务结论但未改代码，仍留在这里；改动落地后再更新现状、关闭对应差异。
- 叶子里留一条确实有用的短原因即可。**删掉这句，会预测错哪个可观察结果？** 若没有反例，源码位置放参考区，调查过程放日志，疑似改错的理由放开放卡；不要把方法翻译成散文。

### 现状页：`canon/loan/period.md`

```markdown
# 借期
<!-- id: PERIOD -->

每张借阅单的借期都是七天，预约书也一样。

## 参考
- **证据**：`app/src/main/java/books/Period.java#L12-L17`
```

正文从 ID 到第一个二级标题。`## 参考` 里可写 `- **依赖**：ID`、证据或 scope。`tree` 看目录上下级，`impact` 查谁依赖谁，两者不是同一张图。例如标签节点 `LABEL` 依赖 `PERIOD`：改借期会牵动标签，跟两个页面是否相邻无关。

### 差异卡：`open/reservations.md`

```markdown
# 预约书是否改借三天？
关联：PERIOD

馆员要求预约书三天归还。当前仍是七天；旧单是否追溯待定。
```

`关联：ID` 是可选的一行；可重复，多 ID 也可用顿号分隔。代码围栏里的示例不算挂钩。卡不产生依赖边、不进盲写包、不参与验收指纹。

```sh
python3 catnest.py --root "$NEST" tree
python3 catnest.py --root "$NEST" impact PERIOD  # 直接、间接依赖者，以及这些节点和自身的差异卡
python3 catnest.py --root "$NEST" review PERIOD  # 只看直接挂在 PERIOD 的卡
python3 catnest.py --root "$NEST" review         # 连同未挂钩、指向不存在 ID 的卡一起检查
```

## 盲写和验收

```sh
python3 catnest.py --root "$NEST" assemble --node LABEL > /tmp/label-packet.md
```

只把**实际导出的这份包**给隔离写手，不给仓库、开放卡、裁判或考卷。包包含目标和一跳依赖的 ID 与契约正文，不含源码路径、证据行号。改借期正文会换包；改开放卡、证据行号或 scope 不会。调用关系没登记，工具不会替人发现它。

用另一方提供的独立裁判验收。裁判脚本放在 `probes/probe_*.py`，头部用 `# blind: LABEL`、`# atoms: LABEL`、`# candidate: artifacts/label.py` 声明对象。裁判从外部证据判断候选是否正确，而不是用候选实现给自己出考卷。

```sh
python3 catnest.py --root "$NEST" accept --node LABEL --repo "$REPO" \
  --package-file /tmp/label-packet.md --implementation-file "$NEST/artifacts/label.py"
python3 catnest.py --root "$NEST" check --all --repo "$REPO"
python3 catnest.py --root "$NEST" check --mutate --repo "$REPO"
python3 catnest.py --root "$NEST" coverage --repo "$REPO" --ref HEAD
```

错包、错卷退出 2；裁判不通过退出 1。二者都不写通过回执。`check --mutate` 验的是故意破坏约束时探针能不能变红，不代表未测行为正确。`coverage` 当前的代码分母是指定 Git 提交中 `src/main/java` 下的生产 Java 文件；scope 不是证据，挂了节点的开放卡也不算已覆盖。

## 浪花沉淀、水位防悬置与交叉火炼

绝不拿语义压缩替代字面检索（`grep`/单文件直读）。把全仓每个文件硬抄成 10 行电报体，只会制造有损摘要和维护债；真正值得写进 `canon/` 的只有**撞击处（浪花）**：跨文件路线与兜底链、全局隐形约定、以及现状与意图之间的裂缝。

维护时只守三条直觉：

1. **靠使用生长，不搞全仓静态大编目**：平时改代码或排障撞墙（答漏路线、猜错兜底、绕了多个文件才摸清暗线）时，只在撞击处顺手沉淀几行；没撞过墙的直白代码留给工具现搜。
2. **路径水位与防悬置**：一段话相对从根目录一路走下来的上下文，必须既不**淹在水下**（沿途已可推导出，属冗余直接删），也不**飘在半空**（上游路径未呼唤、周围与下游也无人消费的悬置类名/码表，直接删或下沉）。
3. **跨分支交叉坍缩**：定期用 `catnest forge` 把不同分支的节点放进同一上下文对比——两三处显出同构倾向时，抽出公共抽象上提到公共父层，让子页坍缩成「套用抽象 + 本地偏差」；源码本身未收口的记入 `open/`。

```sh
python3 catnest.py --root "$NEST" forge --stats                    # 看全窝净长度 L_total、肥大Top-5 与偏薄Top-5
python3 catnest.py --root "$NEST" forge --k 3 [--seed 42]          # 随机跨不同顶级分支抽 3 个节点做交叉火炼
python3 catnest.py --root "$NEST" forge --nodes ID1,ID2,ID3        # 定向火炼并复算炼后净长度变化
```
