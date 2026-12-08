# 统一蓝图、写入计划与阶段验收

地图实作流程由 AI 执行。普通查法与基础模板可从 ask.py 直接检索。答疑交付完整中文 GUI 触发树、变量和可执行的测试步骤。地图实作另需用户已授权的目标地图与实机证据。使用当前项目已有的 Python 3.8+。

## 从蓝图到写入

同一次编辑器实例重新扫描后，如果唯一差别是采集时间，可继续复用已验证的探针。在索引中加 `catalog_artifact`，填写原运行目录中 `catalog.json` 的 `path` 和 `sha256`，后者须等于 `catalog_sha256`。程序回读原件并逐字段比较两份目录，仅忽略 `checkedUTC`；保留实例、地图对象和原始探针回读检查。任一实质字段变化时需重新确认该结构。

1. 从当前官方 MCP 读取节点定义。独立核对编辑器实例、实际打开的完整地图路径和接口地址。可用同一进程的 PID 与启动时间作为实例标识。MCP 返回的地图内部名称可能与另一张地图相同。
2. 从需求建立一份蓝图。发生条件、作用对象和预期结果要一致。影响主行为的歧义先澄清。答疑用 answer，实作用 implement。prepare 生成 trigger-tree.md 和本次输入指纹。旧格式的 payload.json 可供检查平铺结构，正式写入使用 write-plan.json。每轮用新目录。
3. 实作先生成 write-plan.json。用当前实例、地图路径及实际文件核对准备时状态。计划含官方调用名和参数，分类与触发索引按当前实例回读补齐。变量的 array 转成 is_array，数组大小按当前工具 schema 另行核对。先查已有变量和触发身份，保护作者内容。写入时使用计划中的调用，逐批回读。
4. 未知的 preset 必须按当前编辑器定义或最小探针确认。当前节点定义直接给出的默认预设可用。其它键可附在扫描快照的 presets 对象内，按参数类型列出已核对的内部键。显示文字和底层数值不可直接代替内部键。保留来源随本轮文件一起核对。
5. 复杂结构须用当前实例最小探针的实际回读导出分组。探针在已明确的测试副本进行，每个分支放一个可区分的节点，连空分支的写法也先单独验证。未经核实的节点或参数先停下这批写入，给出已可核对的设计。探针的资料格式见下方。 已有探针索引可传给 --adapter 复用；必须通过当前实例标识、目录快照指纹和原始回读文件指纹的既有检查。版本号相同不足以替代这三项。找不到匹配证据时，在已获授权的测试副本补测该结构。
6. 正式空触发创建用带 --run 的安全入口。探针才用 --probe。当前写入计划程序不替模型调用整个批次。宿主仍能提供原始 MCP 工具时，实作方必须遵守本入口的结果。续接先对照本轮记录和实物，部分写入失败先停止本批。

```text
python -X utf8 scripts/workflow.py prepare --catalog 当前扫描.json --blueprint 本题蓝图.json --run 本题新目录 --mode implement --map-identity "地图完整路径" --model "实际模型" --editor-instance "本次实例标识"
python -X utf8 scripts/workflow.py write-plan --run 本题新目录 --map-identity "地图完整路径" --editor-instance "本次实例标识"
python -X utf8 scripts/workflow.py record --run 本题新目录 --stage structure --status passed --evidence 结构回执.json --note "保存后重新核对" --map-identity "地图完整路径"
python -X utf8 scripts/workflow.py report --run 本题新目录
```

复杂结构的 write-plan 增加 --adapter 探针索引.json。模型无法可靠识别时，prepare 的 --model 填 unknown。目录和文件路径有空格时加双引号。

## 蓝图和探针格式

- 顶层 schema_version 为 1，包含 variables 数组、非空 triggers 数组。变量提供 name/type，以及本题要求核对的 array、array_size、initial_value、is_init。触发提供 name，明确 events、conditions、actions 三个数组。可声明 enabled。
- 节点提供当前内部键 name、parameters 数组，可附已核对的中文 label。形参对象使用 type/type_name/value，value 始终为字符串。函数参数内的 value 为函数键，func_params 为参数数组。数组下标使用可递归校验的 array_index 参数对象。不同版本的实际写法仍需目标实例探针。
- 事件、条件和动作分开。IfThenElseMultiple 用 conditions、then、else 三个 blocks，条件至少一个。ForLoopAMultiple、ForLoopBMultiple、ForLoopVarMultiple 用 body。DzTriggerRegisterKeyEventMultiple、DzTriggerRegisterMouseEventMultiple 用 callback。空块用 []。未经验证的其他块保留为阻塞项。
- assumptions 和 dependencies 可补假设、物编、素材和库依赖。tests 和按需 multiplayer_tests 列每个用例的 id、action、expected。实作至少有一个可观察用例。以本题风险覆盖正常、关键边界与失败路径。
- 探针索引填 schema_version: 1、editor_instance、catalog_sha256（state.json 的 inputs 里 catalog.json 值）、probes。probes 按父节点内部键索引，值含 markers（块名到各自独特的子节点名）及 readback（原始 get_trigger 结果的 path 和 sha256）。原始回读应包含一个该父节点及所有标记。程序实际从回读提取分组，拒绝重复或缺标记。最小探针只证明已观察到的结构编码，正式回读仍要检查。

## 什么证据能记录通过

每个 passed 回执是 JSON，含 schema_version: 1、stage、editor_instance、blueprint_sha256（取 state.json 的 inputs 里 blueprint.json 值）和 source_map。每个文件项使用 path 和 sha256，路径可相对回执目录。保存独立快照，切勿用持续追加的共享日志作证据。source_map 是保存并结构验收的候选文件。编译会重写文件时，在结构阶段留存独立副本，将 source_map 指向该副本，同时以 target_path 填准备时的实际地图路径。此后以不同路径追踪编译和启动产物。

| 阶段 | 回执新增字段与判定 |
| --- | --- |
| structure | raw_readback 指向从实际编辑器或已保存 GUI 数据独立提取的标准蓝图格式 JSON。按变量、事件、条件、动作、顺序、启用、分组和参数比较。实际参数缺失时补取保存后的 GUI 数据，无法补取则标 blocked。 |
| compile | method 为 kkwe_full_pipeline，exit_code 为实际编译退出码，started_at 为带时区的实际开始时间。提交 input_script、output_script、pipeline_log、compiler_log、launch_map 和从 launch_map 独立提取的 launch_script。校验日志时间、KKWE 完成标记 Result true、pjass 完成标记、错误行以及输出与启动脚本一致性。无明确成功记录时标 blocked 或 failed。 |
| load_map | launch_map 必须与 compile 一致，observation 为 map_loaded，capture 留下目标地图已载入的画面或实际日志。进程启动、主菜单或 test_map 回执都不能填 map_loaded。 |
| runtime / multiplayer | launch_map、observation: behavior_observed、capture。cases 逐条提供 id、status、observed 和 capture，覆盖各自蓝图内全部用例。用户实测需登记实际版本和结果。 |
| reopen | launch_map、observation: reopened、capture。退出后重新打开同一份交付文件并确认本题关键行为。 |

failed 保留实际错误文件和观察说明。blocked 写明缺失证据，not_run 表示未执行。程序检查本轮输入、文件哈希、结构差异、编译日志完成标记和阶段关系。编辑器身份及截图语义仍需执行者如实观察。更换蓝图、候选文件或编辑器实例时重新准备，旧通过结果不沿用。最终以完整触发树和 report.md 交付。无需作者手填上述文件。


## 地图对象与证据采集

预放置区域、单位、物品、可破坏物、镜头和声音是地图对象引用。需要用到时，从当前已保存的目标地图归档提取 war3map.j，给 prepare 加 --map-script。程序从全局声明读取对象标识与类型，把脚本随蓝图封存。地区示例：已核对为 rect 的 gg_rct_camp，用 type=variable、type_name=rect、value=gg_rct_camp，选择接收 rect 的节点。类型按实际声明，与对象显示名称无关。复用旧脚本前先核对实际文件，新增或重命名对象后先保存并重新提取。导出工具由现有环境提供。

保存后可用以下命令自动读取实际触发与字符串表，保存源地图快照，转换回读并登记结构。普通 GUI 变量和已核实的地图对象按各自范围处理。

    python -X utf8 scripts/collect_evidence.py structure --run "本题目录" --map-identity "当前保存的地图绝对路径" --editor-instance "本次实例标识" --editor-url "当前 MCP 地址" --expected-map "当前地图内部名称"

复杂节点使用本轮 write-plan 导出的已验证组号。遇到未知组、缺失的嵌套参数或缺少字符串表项，保留原始回读并报告缺口。

完整编译后可用 collect_evidence.py compile 采集编译证据。用 --help 查看参数。提供编译前记录的带时区开始时间、实际 KKWE 和 pjass 日志、输入与输出脚本、启动地图以及从该地图提取的脚本。采集器要求选定时间范围内存在唯一匹配的编译退出和编辑器成功记录，并保留证据快照。若同一份共享日志混入多次编译，先截取对应一次，保留原时间和退出回执。游戏载入、操作和重开仍按实际观察追加回执。
