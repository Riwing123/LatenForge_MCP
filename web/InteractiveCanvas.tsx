import {useLayoutEffect, useRef, useState} from 'react'
import type {KeyboardEvent, PointerEvent} from 'react'
import './interactive.css'

type Label = {zh: string, en: string}
type XY = [number, number]
type Box = [number, number, number, number]
type Patch = Record<string, number>
export type SceneNode = {
  x: number, y: number, label?: Label
  bx?: string, sx?: number, minX?: number, maxX?: number, stepX?: number
  by?: string, sy?: number, minY?: number, maxY?: number, stepY?: number
}
export type SceneShape = {
  kind: 'line' | 'polyline' | 'bezier' | 'path' | 'arrow' | 'grid' | 'ellipse' | 'rect' | 'polygon'
  points: number[], dashed?: boolean, muted?: boolean, divisions?: number
}
export type Scene = {
  id: string, label: Label, viewBox?: Box, overlay?: boolean
  nodes: SceneNode[], shapes: SceneShape[]
}
type Props = {
  scene: Scene, width: number, height: number, scale: number, overlay: boolean
  controlLabels?:Record<string,{label?:string,unit?:string}>
  read: (field: string) => number, change: (patch: Patch) => void
  finish: () => void, cancel: () => void, lang: keyof Label
}
type Gesture = {
  scene: Scene, index: number, pointer: number | null, start: XY
  initial: Patch, latest: Patch
}

function geometry(shape: SceneShape, nodes: XY[], pixel: number, endHandle: boolean) {
  const points = shape.points.map(i => nodes[i])
  if (points.length < 2 || points.some(p => !p)) return ''
  const [[x, y], [u, v]] = points
  const width = u - x, height = v - y
  const start = 'M' + points[0]
  switch (shape.kind) {
    case 'bezier': case 'path':
      return start + 'C' + points.slice(1).join(' ')
    case 'ellipse': {
      const arc = 'A' + Math.abs(width / 2) + ',' + Math.abs(height / 2) + ' 0 1 0 '
      const cy = (y + v) / 2
      return 'M' + x + ',' + cy + arc + u + ',' + cy + arc + x + ',' + cy + 'Z'
    }
    case 'rect': case 'grid': {
      let path = start + 'H' + u + 'V' + v + 'H' + x + 'Z'
      if (shape.kind === 'rect') return path
      const n = Math.min(40, shape.divisions ?? 6)
      for (let i = 1; i < n; i++) {
        path += 'M' + (x + width * i / n) + ',' + y + 'V' + v
        path += 'M' + x + ',' + (y + height * i / n) + 'H' + u
      }
      return path
    }
    case 'arrow': {
      const a = Math.atan2(height, width), length = Math.hypot(width, height)
      const inset = endHandle ? Math.min(length, 8 * pixel) : 0
      const head = [u - inset * Math.cos(a), v - inset * Math.sin(a)]
      const r = Math.min(6 * pixel, (length - inset) / 2)
      const tip = (angle: number) => [head[0] - r * Math.cos(angle), head[1] - r * Math.sin(angle)]
      return start + 'L' + head + 'M' + tip(a - .55) + 'L' + head + 'L' + tip(a + .55)
    }
    default: return start + 'L' + points.slice(1).join(' ') + (shape.kind === 'polygon' ? 'Z' : '')
  }
}

function axes(n: SceneNode) {
  return [
    {field: n.bx, base: n.x, gain: n.sx ?? 1, min: n.minX, max: n.maxX, step: n.stepX},
    {field: n.by, base: n.y, gain: n.sy ?? 1, min: n.minY, max: n.maxY, step: n.stepY}
  ]
}

const directions: Record<string, XY> = {
  ArrowUp: [0,-1], ArrowDown: [0,1], ArrowRight: [1,0], ArrowLeft: [-1,0]
}
const terms: Record<string, Label> = {
  temp: {zh:'色温', en:'Warmth'}, ev: {zh:'曝光', en:'Exposure'}, tint: {zh:'色调', en:'Tint'},
  contrast: {zh:'对比度', en:'Contrast'}, sat: {zh:'饱和度', en:'Saturation'},
  highlights: {zh:'高光', en:'Highlights'}, shadows: {zh:'阴影', en:'Shadows'},
  fade: {zh:'褪色', en:'Fade'}, vignette: {zh:'暗角', en:'Vignette'},
  localEV: {zh:'局部曝光', en:'Local EV'}, localSat: {zh:'局部饱和度', en:'Local saturation'},
  r: {zh:'半径', en:'Radius'}, opacity: {zh:'不透明度', en:'Opacity'},
  feather: {zh:'羽化', en:'Feather'}, dx: {zh:'横移', en:'ΔX'}, dy: {zh:'纵移', en:'ΔY'}
}

export function InteractiveCanvas(props: Props) {
  return <Surface key={props.scene.id} {...props} />
}

function Surface({scene: incoming, width, height, scale, overlay, read, change, finish, cancel, lang, controlLabels}: Props) {
  const group = useRef<SVGGElement>(null)
  const handles = useRef<(SVGGElement | null)[]>([])
  const active = useRef<Gesture | null>(null)
  const [draft, setDraft] = useState<Patch | null>(null)
  const [focus, setFocus] = useState(-1)
  const [ratio, setRatio] = useState(1)
  // A streamed replacement must not change the mapping under a captured pointer.
  const scene = active.current?.scene ?? incoming
  const [x, y, w, h] = overlay ? [0, 0, width, height] : (scene.viewBox ?? [0, 0, width, height])
  const pixel = 1 / Math.max(.00001, overlay ? scale : ratio)
  const value = (field: string) => draft?.[field] ?? read(field)
  const coords = scene.nodes.map(n => axes(n).map(a =>
    a.base + (a.field ? value(a.field) * a.gain : 0)) as XY)
  const controls = scene.nodes.flatMap((n, i) => n.bx || n.by ? [i] : [])
  const selected = controls.includes(focus) ? focus : controls[0]
  const pad = !overlay && controls.length === 1 && scene.nodes[selected].bx && scene.nodes[selected].by
  const title = scene.label[lang]
  const label = (i: number) => scene.nodes[i].label?.[lang] ?? title
  const display = (i: number) => {
    const {bx, by} = scene.nodes[i]
    return [bx, by].flatMap(field => {
      if (!field) return []
      const key = field.split('.').at(-1)!
      const layer = /^layers\.(\d+)\.opacity$/.exec(field)
      const info=controlLabels?.[field]
      const axis = layer ? 'L' + (+layer[1] + 1) : info?.label ?? terms[key]?.[lang] ?? key
      const name = bx && by ? axis : scene.nodes[i].label?.[lang] ?? axis
      return [{field, name, text: String(+value(field).toFixed(4))+(info?.unit??'')}]
    })
  }

  useLayoutEffect(() => {
    const svg = group.current?.ownerSVGElement
    if (!svg || overlay) return
    const update = () => {
      if (svg.clientWidth && svg.clientHeight) setRatio(Math.min(svg.clientWidth / w, svg.clientHeight / h))
    }
    const observer = new ResizeObserver(update)
    observer.observe(svg)
    update()
    return () => observer.disconnect()
  }, [overlay, w, h])

  function end(commit: boolean) {
    const g = active.current
    if (!g) return
    active.current = null
    const handle = handles.current[g.index]
    if (g.pointer !== null && handle?.hasPointerCapture(g.pointer)) handle.releasePointerCapture(g.pointer)
    setDraft(null)
    if (g.initial === g.latest) return
    if (commit && Object.keys(g.initial).some(k => g.initial[k] !== g.latest[k])) finish()
    else cancel()
  }

  const abort = useRef(cancel)
  abort.current = cancel
  useLayoutEffect(() => () => {
    const g = active.current
    if (g && g.latest !== g.initial) abort.current()
    active.current = null
  }, [])

  function begin(index: number, pointer: number | null, start: XY) {
    const initial: Patch = {}
    for (const {field} of axes(scene.nodes[index])) if (field) initial[field] = read(field)
    active.current = {scene, index, pointer, start, initial, latest: initial}
    setDraft(initial)
    setFocus(index)
  }

  // Pointer movement uses document units. Keys use parameter steps in screen direction.
  function update(delta: XY, keyboard = false) {
    const g = active.current!
    const patch = {...g.latest}
    axes(g.scene.nodes[g.index]).forEach(({field, gain, min, max, step}, axis) => {
      if (!field || !gain || (keyboard && !delta[axis])) return
      if (!keyboard && Math.abs(delta[axis]) < 1e-8) {
        patch[field] = g.initial[field]
        return
      }
      const diff = delta[axis] / gain
      const increment = step ?? (/^warp\.\w+$|^layers\.|^custom\./.test(field) ? .01 : 1)
      let n = keyboard ? g.latest[field] + delta[axis] * Math.sign(gain) * increment
        : g.initial[field] + diff
      if (step && !keyboard && diff) n = Math.round(n / step) * step
      patch[field] = Math.max(min ?? -Infinity, Math.min(max ?? Infinity, +n.toFixed(9)))
    })
    if (Object.keys(patch).every(k => patch[k] === g.latest[k])) return
    g.latest = patch
    setDraft(patch)
    change(patch)
  }

  function local(e: PointerEvent): XY {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(group.current!.getScreenCTM()!.inverse())
    return [p.x, p.y]
  }
  function down(e: PointerEvent, i: number, jump = false) {
    if (e.button !== 0 || !e.isPrimary) return
    e.stopPropagation()
    e.preventDefault()
    if (active.current?.pointer === null) end(true)
    if (active.current) return
    const handle = handles.current[i]!
    handle.focus({preventScroll:true})
    handle.setPointerCapture(e.pointerId)
    begin(i, e.pointerId, jump ? coords[i] : local(e))
    if (jump) move(e)
  }
  function move(e: PointerEvent, last = false) {
    const g = active.current
    if (!g || g.pointer !== e.pointerId) return
    e.stopPropagation()
    const [px, py] = local(e)
    update([px - g.start[0], py - g.start[1]])
    if (last) end(true)
  }
  function interrupt(e: PointerEvent) {
    if (active.current?.pointer !== e.pointerId) return
    e.stopPropagation()
    end(false)
  }
  function key(e: KeyboardEvent, i: number) {
    if (e.key === 'Escape' && active.current) {
      e.preventDefault()
      e.stopPropagation()
      end(false)
      return
    }
    if (!Object.hasOwn(directions, e.key)) return
    e.preventDefault()
    e.stopPropagation()
    if (!active.current) begin(i, null, coords[i])
    if (active.current?.pointer === null) {
      update(directions[e.key].map(v => v * (e.shiftKey ? 10 : 1)) as XY, true)
    }
  }
  const canvas = <g ref={group} className={'pc-scene' + (overlay ? ' pc-overlay' : '')}
    data-scene={scene.id} role="group" aria-label={title}
    onPointerMove={e => move(e)} onPointerUp={e => move(e, true)} onPointerCancel={interrupt}
    onLostPointerCapture={interrupt} onDoubleClick={e => e.stopPropagation()}>
    {pad && <rect className="pc-pad" x={x} y={y} width={w} height={h}
      onPointerDown={e => down(e, selected, true)} />}
    {scene.shapes.map((shape, i) => <path key={i} d={geometry(shape, coords, pixel, controls.includes(shape.points[1]))}
      className={shape.kind === 'grid' ? 'pc-grid' : shape.muted ? 'pc-guide' : 'pc-line'}
      strokeDasharray={shape.dashed ? '4 4' : undefined} />)}
    {scene.nodes.map((node, i) => !node.bx && !node.by && node.label &&
      <circle key={i} cx={node.x} cy={node.y} r={3 * pixel} fill="#fcf9f2" stroke="#101011" strokeWidth={pixel}>
        <title>{label(i)}</title>
      </circle>)}
    {pad && <path className="pc-cross"
      d={'M' + x + ',' + coords[selected][1] + 'h' + w + 'M' + coords[selected][0] + ',' + y + 'v' + h}/>}
    {controls.map(i => {
      const {bx, by} = scene.nodes[i]
      const values = display(i).map(v => v.name + ' ' + v.text).join(' · ')
      const text = bx && by ? label(i) + ' · ' + values : values
      return <g key={i} ref={el => {handles.current[i] = el}}
        transform={'translate(' + coords[i] + ') scale(' + pixel + ')'}
        tabIndex={0} role="group" aria-label={text} aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown Escape"
        className="pc-handle" data-index={i} data-active={active.current?.index === i}
        style={{cursor: bx && by ? 'move' : bx ? 'ew-resize' : 'ns-resize'}}
        onFocus={() => setFocus(i)} onPointerEnter={() => {if (!active.current) setFocus(i)}}
        onPointerDown={e => down(e, i)} onKeyDown={e => key(e, i)}
        onKeyUp={e => {if (Object.hasOwn(directions, e.key) && active.current?.pointer === null) end(true)}}
        onBlur={() => {if (active.current?.index === i) end(active.current.pointer === null)}}>
        <title>{text}</title>
        <circle r={14} fill="transparent"/>
        <circle className="pc-ring" r={9.5} />
        <circle r={6.5} fill="#fcf9f2" stroke="#101011" strokeWidth={1.5}/>
        <circle className="pc-core" r={4}/>
      </g>
    })}
  </g>
  if (overlay) return canvas
  const shown = controls.length > 3 ? [selected] : controls
  const warm = pad && scene.nodes[selected].bx === 'develop.temperature' && scene.nodes[selected].by === 'develop.exposure'
  return <figure className="pc-figure">
    <figcaption><strong>{title}</strong>
      <div>{shown.map(i => <button key={i} type="button" tabIndex={-1} data-current={i === selected}
        onClick={() => handles.current[i]?.focus({preventScroll:true})}>
        {display(i).map(v => <span key={v.field}>{v.name} <b>{v.text}</b></span>)}
      </button>)}</div>
    </figcaption>
    <svg className={'pc-plane' + (warm ? ' pc-warm' : '')} viewBox={[x,y,w,h].join(' ')}
      style={{aspectRatio: w / h}}>{canvas}</svg>
  </figure>
}
