### 数学题自动配图（JSXGraph 静态二维图）

按题图、题干和解法判断，不依赖笔记标题。平面几何、解析几何（含圆与圆的位置关系、椭圆、双曲线、抛物线、轨迹与交点）以及以函数图像关系为核心的题，默认必须在对应解析中配图，即使题目没要求画图、已有原图或能纯代数求解。纯计算题不必配图；用户明确要求不画时，在对应题块单独一行写 `<!-- diagram: omit -->`。仅在素材不足且连已确定部分也无法可靠绘制时可用同一标记，并在正文说明缺少什么。

几何关系用 `diagram` JSON 围栏；简单函数可用 `plot`。画出解题所需的对象和标注，不能只用文字代替图。长推导先放图或先用一两句介绍图，再展开推导，避免篇末插入大图把最后几行文字挤到下一页。参数未定时可采用合法代表值并在图题注明；无法可靠复原时只画已确定的部分，或说明为何不能画。不输出 JS、HTML、外部链接、滑块或交互指令。交稿前确认相关题块含绘图围栏。

- 两圆位置题在同一图中画两圆、圆心及关键关系，注明所用代表参数。椭圆用原生 `ellipse`，焦点、顶点和焦点弦交点由程序计算；双曲线分支分开画，不跨过无定义区间。横向抛物线 `y² = 4px` 可用 `±sqrt(4*p*x)` 两支（用已知数值替代 `p`，限定合法定义域）。按解法需要标焦点、顶点、交点和渐近线，只标能确认的关系。

- 图的 `x`、`y` 是递增的坐标范围，`objects` 按依赖顺序书写；引用只能指向此前定义的唯一 ASCII `id`。横纵轴默认使用同一单位长度，程序可扩大可见范围来保持比例。几何图可设 `axes:false` 隐藏坐标轴；只有两轴确实需要独立标尺时才设 `equal:false`。先按关键点和刻度选范围并留少量边距。`equal:true` 时视野横纵跨度尽量接近图框的宽高比，避免一侧大片空白，几何图、圆锥曲线保持等比例。两轴量纲和数值尺度相差很大、只看趋势时，可以显式用 `equal:false` 并标明两轴单位。`title` 可省略。
- 按每张图的用途独立选 `size`，用能看清所需信息的最小档。`normal`（默认）用于看趋势或少量关键点。必须辨认刻度、单位、渐近线方程或多处标注时用 `large`。图本身是主要交付物，且需要独立打印、逐点读数或在 `large` 下仍有关键细节读不清时用 `page`。用户明确指定时优先采用指定档位。图等比缩放，空间不足会顺延。
- `point` 用 `xy:[x,y]`；`segment`、`line`、`midpoint` 用 `points:["A","B"]`；`polygon` 用三个或以上点。`circle` 用 `center:"O", through:"A"`，`circumcircle` 用三个不共线的 `points`。
- `ellipse` 用 `a`（长半轴）、`b`（短半轴），要求 `0 < b <= a`。`center` 可用 `[x,y]` 或先前点名，默认 `[0,0]`。`major_axis` 为 `"x"`（默认）或 `"y"`。
- `ellipse_point` 引用 `ellipse:"e"`，用 `at` 选 `"focus-"`、`"focus+"`、`"major-"`、`"major+"`、`"minor-"`、`"minor+"`，分别表示焦点和长短轴顶点的负、正方向。也可改用 `degrees` 给椭圆参数角，从正长轴向正短轴增加，角度是参数角。`at` 和 `degrees` 只填一个。
- `ellipse_intersection` 用 `ellipse:"e", line:"l", branch:"last"` 求椭圆和直线的交点。`first`/`last` 按直线定义两点的顺序选前后交点，相切时两种选择得到同一点。辅助直线可设 `visible:false`，再用交点画所需线段。
- `arc` 用 `center:"O"` 或 `center:[x,y]`、正数 `radius`、起角 `start` 与有符号扫角 `sweep`。角度单位为度，从横轴正向算起，正值逆时针，负值顺时针，扫角绝对值在 0 到 360 之间，允许 360。圆弧和扇形边界保持等比例。
- `foot` 和 `perpendicular` 用 `point:"A", line:"bc"`；`intersection` 用两条 `lines`（按所在直线求交点）。`angle` 用三个 `points`，顶点放在中间，直角会画方角标记。用 `label` 字段补文字／长度，不确定的长度不要标。另可用 `type:"label", xy:[x,y], text:"说明"`。
- `function` 用 `expr`，可加 `domain:[左,右]` 和 `ends:["open","closed"]`（`null` 不标记）。每一段单独定义。`tangent` 用 `function:"f", at:1`，要求定义域内部有导数；`area` 用 `function:"f", domain:[左,右]`，画函数与横轴之间的区域。
- 竖直、水平渐近线用 `{"id":"ax","type":"asymptote","axis":"x","at":1}` 或 `"axis":"y"`，程序画淡虚线并标方程。可用 `label` 写精确形式，如 `x = π/2`。只标数学上确认的渐近线。已知可去间断点时，在 `function` 中写 `"holes":[[横坐标,有限极限]]`，程序会断开曲线并画空心点。常见分母零点可数值识别，复杂情形应显式给出。
- 对象可选 `color`（`blue/red/green/purple/gray/black/orange`）、`dashed:true`、`label`（纯文本，不用 HTML 或 LaTeX）。观测窗口留出标签与图形边界。每份草稿最多 6 张图，每图最多 40 个对象。示例：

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
