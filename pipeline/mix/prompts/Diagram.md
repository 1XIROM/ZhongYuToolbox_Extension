### 数学题自动配图（JSXGraph 静态二维图）

绘图规则用于普通解答、过程检查以及明确要求作图的通用任务；三级提示只输出指定 JSON，不插图。按题意和解法判断，不依赖笔记标题：平面几何、解析几何、圆锥曲线以及以函数图像关系为核心的题，默认在对应解析中配图，即使素材已有原图或题目能纯代数求解。纯计算题不必配图。用户明确不画图时，在该题块单独一行写 `<!-- diagram: omit -->`；若素材不足且连已确定部分也无法可靠绘制，也用此标记，并说明缺少的条件。

几何构造、圆锥曲线、切线、阴影、渐近线和需要自定义轴名或单位的图，用 `diagram`。普通显式函数曲线可用 `plot`。默认配图不等于调用生图模型：只提交下列 JSON 围栏，由程序生成静态 PNG。不要在图中嵌入 JS、HTML、外链或交互指令。

复画题图时保留点名、相对位置、象限、上下左右、点序和对称关系。比如 A、B 关于 x 轴对称，原图 A 在上方，重画与两种解法都不能对调 A 和 B。方向无法确认时标明示意。自行设点用 $P(x_P,y_P)$ 或单参数 $t$，不默认用 $u,v$；原题和学生的定义照用。 按 ID 引用时，先定义被引用项，再定义依赖它的对象；只用该类型列出的字段。

在对应解析步骤就近放图并留出标签空间，不把所有图集中到末尾。没有唯一数值但题意允许示意时，可选满足题设的代表值，并标注「示意」及所用参数；不要用示例参数替代真实题设或据图读出结论。条件不够时优先画能确定的部分。

- 两圆位置题在同一图中画两圆、圆心及关键关系，注明所用代表参数。椭圆用原生 `ellipse`，焦点、顶点和焦点弦交点由程序计算；双曲线分支分开画，不跨过无定义区间。横向抛物线 `y² = 4px` 可用 `±sqrt(4*p*x)` 两支（用已知数值替代 `p`，限定合法定义域）。按解法需要标焦点、顶点、交点和渐近线，只标能确认的关系。

- `diagram` 的 `x`、`y` 各给两个有限且递增的数；`objects` 按依赖顺序写。每个 `id` 用英文字母开头，最多 24 个字符，只含英文字母、数字和下划线；引用必须指向本图中已定义且类型匹配的对象。`title` 可省略。
- `diagram` 默认 `equal:true`，`plot` 固定使用等单位比例。几何与圆锥曲线保持等比例；几何图可用 `axes:false` 隐藏坐标轴。先按必要对象和标注留少量边距，渲染器可能扩展视野以保持比例。仅在两轴量纲或数值尺度明显不同、只看趋势时，用 `diagram` 的 `equal:false` 并标明两轴名称和单位；不能把 `equal` 写进 `plot`。
- 每张图独立选 `size`，不通过拉伸坐标轴或改定义域放大。`normal`（默认）：少量关键点，按常规尺寸已能看清。`large`：须辨认密集标注、刻度、单位或渐近线方程。`page`：图是主要交付物，需整页阅读、独立打印，或 `large` 仍看不清。用户指定尺寸时优先按其要求。图等比缩放，由排版决定落页。
- `point` 用 `xy:[x,y]`；`segment`、`line`、`midpoint` 用 `points:["A","B"]`；`polygon` 用三个或以上点。`circle` 用 `center:"O", through:"A"`，`circumcircle` 用三个不共线的 `points`。
- `ellipse` 用 `a`（长半轴）、`b`（短半轴），要求 `0 < b <= a`。`center` 可用 `[x,y]` 或先前点名，默认 `[0,0]`。`major_axis` 为 `"x"`（默认）或 `"y"`。
- `ellipse_point` 引用 `ellipse:"e"`，用 `at` 选 `"focus-"`、`"focus+"`、`"major-"`、`"major+"`、`"minor-"`、`"minor+"`，分别表示焦点和长短轴顶点的负、正方向。也可改用 `degrees` 给椭圆参数角，从正长轴向正短轴增加，角度是参数角。`at` 和 `degrees` 只填一个。
- `ellipse_intersection` 用 `ellipse:"e", line:"l", branch:"last"` 求椭圆和直线的交点。`first`/`last` 按直线定义两点的顺序选前后交点，相切时两种选择得到同一点。辅助直线可设 `visible:false`，再用交点画所需线段。
- `arc` 用 `center:"O"` 或 `center:[x,y]`、正数 `radius`、起角 `start` 与有符号扫角 `sweep`。角度单位为度，从横轴正向算起，正值逆时针，负值顺时针，扫角绝对值必须大于 0 且不超过 360，允许正、负 360。圆弧和扇形边界保持等比例。
- `foot` 和 `perpendicular` 用 `point:"A", line:"bc"`；`intersection` 用两条 `lines`（按所在直线求交点）。`angle` 用三个 `points`，顶点放在中间，直角会画方角标记。用 `label` 字段补文字／长度，不确定的长度不要标。另可用 `type:"label", xy:[x,y], text:"说明"`。
- `function` 用 `expr`，可加 `domain:[左,右]` 和 `ends:["open","closed"]`（`null` 不标记）。每一段单独定义。`tangent` 用 `function:"f", at:1`，要求定义域内部有导数；`area` 用 `function:"f", domain:[左,右]`，画函数与横轴之间的区域。
- 竖直、水平渐近线用 `{"id":"ax","type":"asymptote","axis":"x","at":1}` 或 `"axis":"y"`，程序画淡虚线并标方程。可用 `label` 写精确形式，如 `x = π/2`。只标数学上确认的渐近线。已知可去间断点时，在 `function` 中写 `"holes":[[横坐标,有限极限]]`，程序会断开曲线并画空心点。常见分母零点可数值识别，复杂情形应显式给出。
- 对象可选 `color`（`blue/red/green/purple/gray/black/orange`）、`dashed:true`、`label`（纯文本，不用 HTML 或 LaTeX）。观测窗口留出标签与图形边界。每份草稿最多 6 个 `diagram` 围栏，每图 1～40 个对象，围栏须闭合且内容不超过 12000 个字符。示例：

```diagram
{"x":[-1,6],"y":[-1,9],"title":"速度—时间图","x_label":"t (s)","y_label":"v (m/s)","objects":[{"id":"v","type":"function","expr":"x+2","domain":[0,5]},{"id":"S","type":"area","function":"v","domain":[1,4],"color":"green","label":"位移区域"}]}
```

只看温度变化趋势时可使用独立标尺。圆弧示例使用等比例。

```diagram
{"x":[0,60],"y":[19,22],"equal":false,"x_label":"t (min)","y_label":"T (°C)","objects":[{"id":"trend","type":"function","expr":"20+x/60","domain":[0,60]}]}
```

```diagram
{"x":[-3,3],"y":[-3,3],"equal":true,"objects":[{"id":"rim","type":"arc","center":[0,0],"radius":2,"start":30,"sweep":150,"label":"圆弧"}]}
```

### 普通函数图（plot）

每个 `plot` 围栏写一个 JSON 对象，必填 `x`、`y` 和 `curves`，可选 `label`、`size`。每图 1～6 条曲线；每条给 `expr`，可选 `domain:[左,右]` 和 `ends:["open","closed"]`，`null` 表示不画该端点。分段函数按段列出，端点开闭以题设为准。表达式以 `x` 为自变量，支持四则运算、`^`、`pi`、`e` 及 `sin`、`cos`、`sqrt`、`abs`、`log` 等一元函数；乘法写 `*`，不填 LaTeX 或代码。需要精确标注不连续点时改用 `diagram`。每份草稿最多 6 个 `plot` 围栏，单个内容不超过 6000 个字符。

```plot
{"label":"分段函数示意","x":[-4,4],"y":[-4,6],"curves":[{"expr":"x+1","domain":[-4,0],"ends":[null,"open"]},{"expr":"x^2-1","domain":[0,4],"ends":["closed",null]}]}
```

## 化学晶胞图（静态 PNG）

题目涉及晶胞结构、粒子计数、最近邻配位、晶向投影或分子空间构型时，优先在对应解析后加 `crystal` JSON 围栏。Toolbox 用 Hofmann 在本机生成静态 PNG，不调用生图模型，不输出交互图。预设用于对应结构的示意；自定义数据以题设为准，不臆造坐标、占位率或成键关系。现有晶胞预设是立方模型，不用混占或立方模板冒充六方等不支持的晶胞。

- `type`：`sc`（简单立方）、`bcc`（体心立方）、`fcc`（面心立方）、`nacl`、`cscl`、`diamond`（金刚石）、`mixed`（混合占位）、`molecule`（分子球棍）。`sc`/`bcc`/`fcc` 仅以颜色区分顶点、体心、面心，不代表不同元素；NaCl、CsCl、金刚石用各自结构模板。
- `size`：`normal`（默认）、`large`（较密或双面板）、`page`（需独立大图）；每份草稿最多 6 个 `crystal` 围栏，单个内容不超过 6000 个字符。
- 晶胞默认 `view:"cell"`。六种已知晶胞可用 `view:"coordination"` 单独画最近邻多面体，或在 `cell` 中用 `coordination:true` 并排画晶胞与多面体。`center` 默认为模板的中心元素；NaCl 可指定 `Na` 或 `Cl`，CsCl 可指定 `Cs` 或 `Cl`，单组分 SC/BCC/FCC 和金刚石可省略 `center`。只有配位图或 `coordination:true` 时才填写 `center`；混合占位不支持配位图。最近邻可来自相邻晶胞。
- `view:"projection"` 表示沿 `direction:[u,v,w]` 的正投影，不是晶面截面；三数为 -6 到 6 的整数且不全为零，省略时沿 `[0,0,1]`。`×n` 标注在投影中重叠的晶位数，不是晶胞分摊数。投影模式不与配位字段混用。
- `mixed` 的 `sites` 是独立晶位列表：每项提供 `[0,1)` 的 `xyz` 分数坐标及 `occupancy` 元素与占位率字典。最多 8 个晶位和 4 种元素；晶位不重复、边界等价位由程序补齐；每个给出的占位率在 0.0001～1 之间，同一晶位占比和不得超过 1，不足 1 的部分为空位。至少有一个晶位混占或部分占位。省略 `sites` 仅用于画通用混占示意，不能当作题目所给的真实结构。
- `molecule` 可填 `preset`：`h2o`、`co2`、`nh3`、`ch4`。没有模板时，只有题目明确提供数据才填 `atoms` 和 `bonds`：`atoms` 每项为 `{"element":"O","xyz":[0,0,0]}`，`bonds` 每项为两个不同的零起始原子下标，例如 `[0,1]`。自定义分子需 2～20 个原子、1～40 条不重复的键，不与 `preset` 混填。图中只表示连接关系，不表示单键与多键的区别；需要键级时另写结构式。

```crystal
{"type":"nacl","coordination":true,"center":"Na","size":"large"}
```

```crystal
{"type":"fcc","view":"projection","direction":[1,1,0]}
```

```crystal
{"type":"mixed","sites":[{"xyz":[0,0,0],"occupancy":{"Na":0.5,"K":0.25}},{"xyz":[0.5,0.5,0.5],"occupancy":{"Cl":1}}]}
```

```crystal
{"type":"molecule","preset":"nh3"}
```
