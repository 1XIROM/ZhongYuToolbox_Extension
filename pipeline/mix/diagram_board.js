'use strict';
(() => {
  const el = id => document.getElementById(id);
  const spec = JSON.parse(el('data').content.textContent);
  el('title').textContent = spec.title;
  el('xlabel').textContent = spec.x_label;
  el('ylabel').textContent = spec.y_label;
  const dx = (spec.x[1] - spec.x[0]) * 0.035, dy = (spec.y[1] - spec.y[0]) * 0.06;
  const board = JXG.JSXGraph.initBoard('board', {
    boundingbox: [spec.x[0] - dx, spec.y[1] + dy, spec.x[1] + dx, spec.y[0] - dy], keepaspectratio: spec.equal,
    axis: false, renderer: 'svg', showNavigation: false, showCopyright: false,
    pan: { enabled: false }, zoom: { enabled: false }, keyboard: { enabled: false }, resize: { enabled: false },
  });
  const txt = { display: 'internal', parse: false, useMathJax: false, useKatex: false, fontSize: 17,
                highlight: false, fixed: true, strokeColor: '#202d40' };
  const hidden = coords => board.create('point', coords, { visible: false, name: '', withLabel: false, fixed: true });
  const lists = points => [points.map(p => p[0]), points.map(p => p[1])];
  const label = (xy, content, ox = 6, oy = 8) => {
    const x = Math.min(board.getBoundingBox()[2] - (Math.max(2, content.length) * 17 + 5) / board.unitX,
                       Math.max(board.getBoundingBox()[0] + 5 / board.unitX, xy[0] + ox / board.unitX));
    const y = Math.max(board.getBoundingBox()[3] + 12 / board.unitY,
                       Math.min(board.getBoundingBox()[1] - 13 / board.unitY, xy[1] + oy / board.unitY));
    board.create('text', [x, y, content], txt);
  };
  board.suspendUpdate();
  if (spec.axes) {
    const a = Math.min(spec.y[1], Math.max(spec.y[0], 0));
    const b = Math.min(spec.x[1], Math.max(spec.x[0], 0));
    const axis = { strokeColor: '#46556a', strokeWidth: 1.4, fixed: true, highlight: false,
                   ticks: { drawZero: false, majorHeight: 8, minorTicks: 0, label: { ...txt, fontSize: 13 } } };
    board.create('axis', [[0, a], [1, a]], axis);
    board.create('axis', [[b, 0], [b, 1]], { ...axis,
      ticks: { ...axis.ticks, label: { ...axis.ticks.label, offset: [8, 0] } } });
  }
  // Render fill shapes first, then lines, then annotation points and text.
  const layer = item => ({ fill: 0, polygon: 0, point: 2, label: 3 }[item.type] ?? 1);
  for (const item of [...spec.items].sort((a, b) => layer(a) - layer(b))) {
    const style = { strokeColor: item.color, strokeWidth: 2.4, fillColor: item.color,
                    dash: item.dashed ? 2 : 0, fixed: true, highlight: false, withLabel: false, name: '' };
    switch (item.type) {
      case 'curve':
        board.create('curve', lists(item.points), { ...style, fillColor: 'none' }); break;
      case 'fill':
        board.create('curve', lists([...item.points, item.points[0]]), { ...style, strokeWidth: 0, fillOpacity: 0.23 }); break;
      case 'segment': case 'line':
        board.create(item.type, item.points.map(hidden), style); break;
      case 'circle':
        board.create('circle', [hidden(item.center), item.radius], { ...style, fillColor: 'none' }); break;
      case 'polygon':
        board.create('polygon', item.points.map(hidden), { ...style, fillOpacity: 0.12, borders: style }); break;
      case 'point':
        board.create('point', item.xy, { ...style, size: 3.7, face: 'o', fillColor: item.open ? 'white' : item.color });
        if (item.label) label(item.xy, item.label);
        break;
      case 'label': label(item.xy, item.label); break;
      default: throw new Error('invalid compiled diagram primitive');
    }
  }
  board.unsuspendUpdate();
  document.body.dataset.diagramReady = 'yes';
})();
