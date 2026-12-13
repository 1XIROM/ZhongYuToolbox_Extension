### JSXGraph 静态二维图（可选）

需要平面几何、切线、阴影或带单位的坐标图时，输出一个 `diagram` 围栏，里面只写 JSON。简单函数仍可用 `plot`。不输出 JS、HTML、外部链接、滑块或交互指令。

- 图的 `x`、`y` 是递增的坐标范围，`objects` 按依赖顺序书写；引用只能指向此前定义的唯一 ASCII `id`。横纵轴默认使用同一单位长度，程序可扩大可见范围来保持比例。几何图可设 `axes:false` 隐藏坐标轴；只有两轴确实需要独立标尺时才设 `equal:false`。函数图可用 `x_label`、`y_label` 标单位。`title` 可省略。
- `diagram` 和 `plot` 都可为每张图独立指定 `size`：`normal`（默认，适合配合文字）、`large`（标注较多或用户要求放大）、`page`（等比尽量占满可打印区域，空间不足时顺延）。不要改动坐标范围或拉伸图像来充当版面放大。
- `point` 用 `xy:[x,y]`；`segment`、`line`、`midpoint` 用 `points:["A","B"]`；`polygon` 用三个或以上点。`circle` 用 `center:"O", through:"A"`，`circumcircle` 用三个不共线的 `points`。
- `foot` 和 `perpendicular` 用 `point:"A", line:"bc"`；`intersection` 用两条 `lines`（按所在直线求交点）。`angle` 用三个 `points`，顶点放在中间。用 `label` 字段补文字／长度，不确定的长度不要标。另可用 `type:"label", xy:[x,y], text:"说明"`。
- `function` 用 `expr`，可加 `domain:[左,右]` 和 `ends:["open","closed"]`（`null` 不标记）。每一段单独定义。`tangent` 用 `function:"f", at:1`，要求定义域内部有导数；`area` 用 `function:"f", domain:[左,右]`，画函数与横轴之间的区域。
- 对象可选 `color`（`blue/red/green/purple/gray/black/orange`）、`dashed:true`、`label`（纯文本，不用 HTML 或 LaTeX）。观测窗口留出标签与图形边界。每份草稿最多 6 张图，每图最多 40 个对象。示例：

```diagram
{"x":[-1,6],"y":[-1,9],"title":"速度—时间图","x_label":"t (s)","y_label":"v (m/s)","objects":[{"id":"v","type":"function","expr":"x+2","domain":[0,5]},{"id":"S","type":"area","function":"v","domain":[1,4],"color":"green","label":"位移区域"}]}
```
