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
  const annotations = [], obstacles = [], curvePixels = new Map();
  const label = (xy, content) => annotations.push({xy, content});
  const screen = ([x, y]) => [board.origin.scrCoords[1] + x * board.unitX,
                            board.origin.scrCoords[2] - y * board.unitY];
  const bounds = [board.canvasWidth, board.canvasHeight];
  const trackCurve = points => {
    let previous;
    for (const point of points) {
      const current = screen(point);
      if (previous) {
        const dx = current[0] - previous[0], dy = current[1] - previous[1];
        const steps = Math.min(256, Math.max(1, Math.ceil(Math.hypot(dx, dy) / 5)));
        for (let i = 0; i <= steps; i++) {
          const x = Math.floor((previous[0] + dx * i / steps) / 5) * 5;
          const y = Math.floor((previous[1] + dy * i / steps) / 5) * 5;
          if (x >= 0 && x < bounds[0] && y >= 0 && y < bounds[1]) {
            curvePixels.set(`${x},${y}`, {x, y, width: 5, height: 5});
          }
        }
      }
      previous = current;
    }
  };
  const asymptotes = spec.items.filter(item => item.type === 'asymptote');
  const axisAt = { x: Math.min(spec.x[1], Math.max(spec.x[0], 0)),
                   y: Math.min(spec.y[1], Math.max(spec.y[0], 0)) };
  const coincides = (axis, at) => spec.axes && Math.abs(at - axisAt[axis]) < 1e-10;
  board.suspendUpdate();
  if (spec.axes) {
    const a = axisAt.y, b = axisAt.x;
    const axis = { strokeColor: '#46556a', strokeWidth: 1.4, fixed: true, highlight: false,
                   ticks: { drawZero: false, majorHeight: 8, minorTicks: 0, label: { ...txt, fontSize: 13 } } };
    const dash = key => asymptotes.some(item => item.axis === key && coincides(key, item.at)) ? 2 : 0;
    const ticksToLeft = asymptotes.some(item => item.axis === 'x' && item.at > b &&
                                         (item.at - b) * board.unitX < 44);
    const ticksAbove = asymptotes.some(item => item.axis === 'y' && item.at < a &&
                                        (a - item.at) * board.unitY < 28);
    board.create('axis', [[0, a], [1, a]], { ...axis, dash: dash('y'),
      ticks: { ...axis.ticks, label: { ...axis.ticks.label, offset: [0, ticksAbove ? 10 : -10] } } });
    board.create('axis', [[b, 0], [b, 1]], { ...axis, dash: dash('x'),
      ticks: { ...axis.ticks, label: { ...axis.ticks.label, offset: [ticksToLeft ? -8 : 8, 0],
        anchorX: ticksToLeft ? 'right' : 'left' } } });
  }
  // Render fill shapes first, then lines, then annotation points and text.
  const hasLabels = spec.items.some(item => item.label);
  const layer = item => ({ fill: 0, polygon: 0, point: 2, label: 3 }[item.type] ?? 1);
  for (const item of [...spec.items].sort((a, b) => layer(a) - layer(b))) {
    const style = { strokeColor: item.color, strokeWidth: 2.4, fillColor: item.color,
                    dash: item.dashed ? 2 : 0, fixed: true, highlight: false, withLabel: false, name: '' };
    switch (item.type) {
      case 'curve':
        if (hasLabels) trackCurve(item.points);
        board.create('curve', lists(item.points), { ...style, fillColor: 'none' }); break;
      case 'fill':
        board.create('curve', lists([...item.points, item.points[0]]), { ...style, strokeWidth: 0, fillOpacity: 0.23 }); break;
      case 'segment': case 'line': {
        if (hasLabels) {
          let [start, end] = item.points;
          if (item.type === 'line') {
            const [left, top, right, bottom] = board.getBoundingBox();
            const dx = end[0] - start[0], dy = end[1] - start[1];
            const clip = (origin, delta, low, high) => {
              if (!delta) return origin >= low && origin <= high ? [-Infinity, Infinity] : [Infinity, -Infinity];
              const endpoints = [(low - origin) / delta, (high - origin) / delta];
              return [Math.min(...endpoints), Math.max(...endpoints)];
            };
            const [x0, x1] = clip(start[0], dx, left, right);
            const [y0, y1] = clip(start[1], dy, bottom, top);
            const t0 = Math.max(x0, y0), t1 = Math.min(x1, y1);
            if (t0 <= t1) trackCurve([t0, t1].map(t => [start[0] + dx * t, start[1] + dy * t]));
          } else {
            trackCurve([start, end]);
          }
        }
        board.create(item.type, item.points.map(hidden), style); break;
      }
      case 'asymptote': {
        const vertical = item.axis === 'x';
        const at = item.at;
        const points = vertical ? [[at, 0], [at, 1]] : [[0, at], [1, at]];
        if (!coincides(item.axis, at)) {
          board.create('line', points.map(hidden), { ...style, strokeWidth: 1.3,
            strokeColor: '#788598', dash: 2, layer: 3 });
        }
        const [left, top, right, bottom] = board.getBoundingBox();
        const xy = vertical ? [at, top - .17 * (top - bottom)] : [left + .24 * (right - left), at];
        label(xy, item.label);
        break;
      }
      case 'circle':
        board.create('circle', [hidden(item.center), item.radius], { ...style, fillColor: 'none' }); break;
      case 'polygon':
        board.create('polygon', item.points.map(hidden), { ...style, fillOpacity: 0.12, borders: style }); break;
      case 'point': {
        board.create('point', item.xy, { ...style, size: 3.7, face: 'o', fillColor: item.open ? 'white' : item.color });
        const [x, y] = screen(item.xy);
        obstacles.push({x: x - 6, y: y - 6, width: 12, height: 12});
        if (item.label) label(item.xy, item.label);
        break;
      }
      case 'label': label(item.xy, item.label); break;
      default: throw new Error('invalid compiled diagram primitive');
    }
  }
  board.unsuspendUpdate();
  const svg = el('board').querySelector('svg');
  for (const node of svg.querySelectorAll('text')) {
    const box = node.getBBox();
    if (box.width && box.height && node.getAttribute('display') !== 'none') obstacles.push(box);
  }
  const curveObstacles = [...curvePixels.values()];
  const overlap = (a, b) => Math.max(0, Math.min(a.x + a.width + 3, b.x + b.width + 3) - Math.max(a.x - 3, b.x - 3)) *
                            Math.max(0, Math.min(a.y + a.height + 3, b.y + b.height + 3) - Math.max(a.y - 3, b.y - 3));
  for (const {xy, content} of annotations) {
    const [x, y] = screen(xy);
    if (!content || x < 0 || y < 0 || x > bounds[0] || y > bounds[1]) continue;
    const fontSize = spec.size === 'normal' ? 20 : 18;
    const text = board.create('text', [xy[0], xy[1], content], { ...txt, fontSize });
    const node = text.rendNode;
    const initial = node.getBBox();
    if (initial.width > bounds[0] - 8) text.setAttribute({fontSize: fontSize * (bounds[0] - 8) / initial.width});
    const measured = node.getBBox();
    let best;
    for (const gap of [9, 20, 36, 56, 80]) {
      for (const [horizontal, vertical] of [[1,-1],[-1,-1],[1,1],[-1,1],[0,-1],[0,1],[1,0],[-1,0]]) {
        const width = measured.width, height = measured.height;
        const left = x + (horizontal > 0 ? gap : horizontal < 0 ? -gap - width : -width / 2);
        const top = y + (vertical > 0 ? gap : vertical < 0 ? -gap - height : -height / 2);
        const box = {x: Math.max(4, Math.min(bounds[0] - width - 4, left)),
                     y: Math.max(4, Math.min(bounds[1] - height - 4, top)), width, height};
        const score = 4 * obstacles.reduce((total, other) => total + overlap(box, other), 0) +
                      curveObstacles.reduce((total, other) => total + overlap(box, other), 0);
        if (!best || score < best.score) best = {box, score};
        if (!score) break;
      }
      if (!best.score) break;
    }
    const {box} = best;
    // Keep the position in JSXGraph coordinates so subsequent updates preserve it.
    text.setPosition(JXG.COORDS_BY_USER, [xy[0] + (box.x - measured.x) / board.unitX,
                                         xy[1] - (box.y - measured.y) / board.unitY]);
    obstacles.push(box);
  }
  document.body.dataset.diagramReady = 'yes';
})();
