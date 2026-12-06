export default function ({ data, parentElement }) {
  const plot = parentElement.querySelector('.trend-plot');
  const footer = parentElement.querySelector('.dash-peak');
  plot.innerHTML = data.svg;
  plot.setAttribute('aria-label', `${data.label}，可用方向键查看数据`);
  const svg = plot.querySelector('svg');
  const guide = svg.querySelector('.trend-guide');
  const line = guide.querySelector('line');
  const marker = guide.querySelector('circle');
  let selected = null;

  function show(index = null) {
    selected = index;
    const point = data.points[index ?? data.peak];
    guide.style.display = point ? '' : 'none';
    footer.hidden = !point;
    footer.textContent = point ? `${index === null ? '峰值 · ' : ''}${point.caption}` : '';
    if (!point) return;
    line.setAttribute('x1', point.x);
    line.setAttribute('x2', point.x);
    line.setAttribute('y1', point.y ?? 22);
    marker.style.display = point.y === null ? 'none' : '';
    if (point.y !== null) {
      marker.setAttribute('cx', point.x);
      marker.setAttribute('cy', point.y);
    }
  }

  function selectAt(event) {
    const bounds = svg.getBoundingClientRect();
    if (!bounds.width) return;
    const x = 324 * (event.clientX - bounds.left) / bounds.width;
    const position = Math.max(0, Math.min(1, (x - 38) / 276));
    const index = Math.round(position * (data.points.length - 1));
    if (index !== selected) show(index);
  }

  plot.onpointermove = selectAt;
  plot.onpointerdown = selectAt;
  plot.onpointerleave = plot.onpointercancel = plot.onblur = () => show();
  plot.onpointerup = (event) => { if (event.pointerType !== 'mouse') show(); };
  plot.onkeydown = (event) => {
    const index = selected ?? data.peak ?? 0;
    const last = data.points.length - 1;
    const targets = { ArrowLeft: Math.max(0, index - 1), ArrowRight: Math.min(last, index + 1),
                      Home: 0, End: last, Escape: null };
    if (!Object.hasOwn(targets, event.key)) return;
    event.preventDefault();
    show(targets[event.key]);
  };
  show();
}
