/**
 * Offline-safe inline SVG craft illustrations for rural artisan products & materials.
 * Zero external CDN dependencies so demos never show broken images offline.
 */

function craftSvg(bg1, bg2, accent, emoji, label) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 240">
    <defs>
      <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stop-color="${bg1}"/>
        <stop offset="100%" stop-color="${bg2}"/>
      </linearGradient>
    </defs>
    <rect width="320" height="240" fill="url(#g)"/>
    <circle cx="270" cy="40" r="65" fill="${accent}" opacity="0.14"/>
    <circle cx="40" cy="210" r="55" fill="${accent}" opacity="0.12"/>
    <text x="160" y="122" font-size="74" text-anchor="middle" dominant-baseline="middle">${emoji}</text>
    <rect x="65" y="182" width="190" height="28" rx="14" fill="white" fill-opacity="0.86"/>
    <text x="160" y="200" font-family="system-ui, sans-serif" font-size="12" font-weight="600" fill="#3B1218" text-anchor="middle">${label}</text>
  </svg>`
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`
}

export const PRODUCT_IMAGE_MAP = [
  { keywords: ['silk', 'mat', 'korai', 'handloom', 'stole', 'saree', 'cushion', 'block-print', 'cotton'], url: craftSvg('#F9EBEF', '#EAD5D8', '#501B24', '🧶', 'Handloom Craft') },
  { keywords: ['cane', 'bamboo', 'lamp', 'basket', 'wall hanging'], url: craftSvg('#F7F1E3', '#EADBC2', '#7C5427', '🧺', 'Bamboo & Cane') },
  { keywords: ['terracotta', 'clay', 'jug', 'pot', 'jar', 'pottery'], url: craftSvg('#FBECE6', '#F1D0C4', '#9C4221', '🏺', 'Terracotta Guild') },
  { keywords: ['indigo', 'dye', 'natural dye'], url: craftSvg('#EBF0F7', '#D3DFEE', '#2B4C7E', '🎨', 'Natural Dye') },
  { keywords: ['yarn', 'jute', 'twine', 'fiber'], url: craftSvg('#F4EFE6', '#E5DAC8', '#6B4F2D', '🧵', 'Raw Fiber & Yarn') },
  { keywords: ['beeswax', 'polish', 'oil'], url: craftSvg('#FDF6DF', '#F5E4B3', '#9A6B16', '🕯️', 'Natural Finish') },
]

const FALLBACK_IMAGES = [
  craftSvg('#F9EBEF', '#EAD5D8', '#501B24', '🧶', 'Artisan Craft'),
  craftSvg('#F7F1E3', '#EADBC2', '#7C5427', '🧺', 'Cluster Craft'),
  craftSvg('#FBECE6', '#F1D0C4', '#9C4221', '🏺', 'Handmade'),
]

export function getProductImage(name = '', existingPhoto = null, fallbackSeed = 0) {
  if (existingPhoto && !existingPhoto.includes('images.unsplash.com')) return existingPhoto
  const lower = (name || '').toLowerCase()
  for (const entry of PRODUCT_IMAGE_MAP) {
    if (entry.keywords.some((kw) => lower.includes(kw))) {
      return entry.url
    }
  }
  return FALLBACK_IMAGES[fallbackSeed % FALLBACK_IMAGES.length]
}
