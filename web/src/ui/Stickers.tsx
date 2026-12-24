import { useEffect, useState } from 'react'
import { STICKERS } from '../data/stickers'

// Real buttons laid over the 3D stickers (Scene.tsx moves them every frame), so they work by tap, mouse and keyboard.
export default function Stickers() {
  const [open, setOpen] = useState<string | null>(null)
  const info = STICKERS.find((s) => s.id === open)

  useEffect(() => {
    if (!open) return
    const close = () => setOpen(null)
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && close()
    const onDown = (e: PointerEvent) => !(e.target as Element).closest?.('.stickers') && close()
    const from = window.scrollY
    const onScroll = () => Math.abs(window.scrollY - from) > 160 && close()
    window.addEventListener('keydown', onKey)
    window.addEventListener('pointerdown', onDown)
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('pointerdown', onDown)
      window.removeEventListener('scroll', onScroll)
    }
  }, [open])

  return (
    <div className="stickers">
      {STICKERS.map((s) => (
        <button
          key={s.id}
          className="sticker-btn"
          data-sticker={s.id}
          aria-label={`${s.name}: where I have used it`}
          aria-expanded={open === s.id}
          onClick={() => setOpen(open === s.id ? null : s.id)}
        />
      ))}
      <div className="sticker-info" data-sticker-info={open ?? ''} role="status">
        {info && (
          <>
            <strong>{info.name}</strong>
            <span>{info.note}</span>
          </>
        )}
      </div>
    </div>
  )
}
