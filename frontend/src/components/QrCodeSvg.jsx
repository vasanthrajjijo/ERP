import { useMemo } from 'react'
import { encodeQrMatrix } from '../utils/qrSvg'

export default function QrCodeSvg({ value, size = 180, className = '', label = 'QR Code' }) {
  const { size: n, modules } = useMemo(() => encodeQrMatrix(value), [value])
  const quiet = 2
  const total = n + quiet * 2

  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${total} ${total}`}
      role="img"
      aria-label={label}
      className={`rounded-xl bg-white p-1.5 border border-line shadow-sm ${className}`}
      shapeRendering="crispEdges"
    >
      <rect width={total} height={total} fill="#FFFFFF" />
      {modules.map((row, r) =>
        row.map((dark, c) =>
          dark ? (
            <rect key={`${r}-${c}`} x={c + quiet} y={r + quiet} width={1} height={1} fill="#1C1917" />
          ) : null
        )
      )}
    </svg>
  )
}
