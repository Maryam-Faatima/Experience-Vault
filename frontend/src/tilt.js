// Pointer tilt for cards (.stat, .step, .auth-card). Sets --rx/--ry/--mx/--my that styles3d.css reads.
const SEL = '.stat, .step, .auth-card'

export function initTilt() {
  if (typeof window === 'undefined') return
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
  if (window.matchMedia('(hover: none)').matches) return
  let cur = null
  const reset = (el) => { el.style.setProperty('--rx', '0deg'); el.style.setProperty('--ry', '0deg') }

  document.addEventListener('pointermove', (e) => {
    const el = e.target instanceof Element ? e.target.closest(SEL) : null
    if (cur && cur !== el) { reset(cur); cur = null }
    if (!el) return
    cur = el
    const r = el.getBoundingClientRect()
    const x = (e.clientX - r.left) / r.width
    const y = (e.clientY - r.top) / r.height
    const max = el.classList.contains('auth-card') ? 3 : 6
    el.style.setProperty('--ry', `${((x - 0.5) * max * 2).toFixed(2)}deg`)
    el.style.setProperty('--rx', `${(-(y - 0.5) * max * 2).toFixed(2)}deg`)
    el.style.setProperty('--mx', `${(x * 100).toFixed(1)}%`)
    el.style.setProperty('--my', `${(y * 100).toFixed(1)}%`)
  }, { passive: true })
  document.addEventListener('pointerleave', () => { if (cur) { reset(cur); cur = null } })
}
