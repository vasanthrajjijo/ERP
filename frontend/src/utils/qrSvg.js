/**
 * Pure-JS ISO/IEC 18004 QR Code encoder (Byte mode, Error Correction Level L, Versions 1-8).
 * Produces a genuine scannable boolean matrix with zero external dependencies.
 */

const GF_EXP = new Uint8Array(512)
const GF_LOG = new Uint8Array(256)
{
  let x = 1
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x
    GF_LOG[x] = i
    x <<= 1
    if (x & 0x100) x ^= 0x11d
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255]
}

function gfMul(a, b) {
  if (a === 0 || b === 0) return 0
  return GF_EXP[GF_LOG[a] + GF_LOG[b]]
}

function rsGenerator(deg) {
  let g = [1]
  for (let i = 0; i < deg; i++) {
    const next = new Array(g.length + 1).fill(0)
    const root = GF_EXP[i]
    for (let j = 0; j < g.length; j++) {
      next[j] ^= g[j]
      next[j + 1] ^= gfMul(g[j], root)
    }
    g = next
  }
  return g
}

function rsRemainder(data, ecCount) {
  const gen = rsGenerator(ecCount)
  const buf = new Array(data.length + ecCount).fill(0)
  for (let i = 0; i < data.length; i++) buf[i] = data[i]
  for (let i = 0; i < data.length; i++) {
    const coef = buf[i]
    if (coef !== 0) {
      for (let j = 0; j < gen.length; j++) {
        buf[i + j] ^= gfMul(gen[j], coef)
      }
    }
  }
  return buf.slice(data.length)
}

// Level L specs: [version, dataCodewords, ecPerBlock, blocksG1, blocksG2, alignCenters]
const VERSION_SPECS = [
  null,
  [1, 19, 7, 1, 0, []],
  [2, 34, 10, 1, 0, [6, 18]],
  [3, 55, 15, 1, 0, [6, 22]],
  [4, 80, 20, 1, 0, [6, 26]],
  [5, 108, 26, 1, 0, [6, 30]],
  [6, 136, 18, 2, 0, [6, 34]],
  [7, 156, 20, 2, 0, [6, 22, 38]],
  [8, 194, 24, 2, 0, [6, 24, 42]],
]

function encodeBytesToCodewords(bytes, spec) {
  const [, dataCw] = spec
  const bits = []
  const pushBits = (val, len) => {
    for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1)
  }
  // Mode 0100 (Byte), 8-bit character count (valid for Versions 1..9)
  pushBits(0b0100, 4)
  pushBits(bytes.length, 8)
  for (const b of bytes) pushBits(b, 8)

  const maxBits = dataCw * 8
  const term = Math.min(4, maxBits - bits.length)
  for (let i = 0; i < term; i++) bits.push(0)
  while (bits.length % 8 !== 0) bits.push(0)

  const out = []
  for (let i = 0; i < bits.length; i += 8) {
    let v = 0
    for (let j = 0; j < 8; j++) v = (v << 1) | bits[i + j]
    out.push(v)
  }
  let padIdx = 0
  while (out.length < dataCw) {
    out.push(padIdx % 2 === 0 ? 0xec : 0x11)
    padIdx++
  }
  return out
}

function buildFinalStream(dataCodewords, spec) {
  const [, totalData, ecPerBlock, g1, g2] = spec
  const totalBlocks = g1 + g2
  const baseLen = Math.floor(totalData / totalBlocks)
  const blocks = []
  const ecs = []
  let offset = 0
  for (let b = 0; b < totalBlocks; b++) {
    const len = baseLen + (b >= g1 ? 1 : 0)
    const slice = dataCodewords.slice(offset, offset + len)
    offset += len
    blocks.push(slice)
    ecs.push(rsRemainder(slice, ecPerBlock))
  }
  const stream = []
  const maxDataLen = Math.max(...blocks.map((b) => b.length))
  for (let i = 0; i < maxDataLen; i++) {
    for (let b = 0; b < blocks.length; b++) {
      if (i < blocks[b].length) stream.push(blocks[b][i])
    }
  }
  for (let i = 0; i < ecPerBlock; i++) {
    for (let b = 0; b < ecs.length; b++) {
      stream.push(ecs[b][i])
    }
  }
  return stream
}

function drawFinder(mat, fixed, r0, c0) {
  const n = mat.length
  for (let dr = -1; dr <= 7; dr++) {
    for (let dc = -1; dc <= 7; dc++) {
      const r = r0 + dr
      const c = c0 + dc
      if (r < 0 || r >= n || c < 0 || c >= n) continue
      const inBox = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6
      const dark =
        inBox &&
        (dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4))
      mat[r][c] = dark
      fixed[r][c] = true
    }
  }
}

function drawAlignment(mat, fixed, cr, cc) {
  for (let dr = -2; dr <= 2; dr++) {
    for (let dc = -2; dc <= 2; dc++) {
      const dark = Math.abs(dr) === 2 || Math.abs(dc) === 2 || (dr === 0 && dc === 0)
      mat[cr + dr][cc + dc] = dark
      fixed[cr + dr][cc + dc] = true
    }
  }
}

function formatBits(maskId) {
  // Error correction level L = 01
  const data = (0b01 << 3) | maskId
  let rem = data << 10
  const poly = 0b10100110111
  for (let i = 14; i >= 10; i--) {
    if ((rem >>> i) & 1) rem ^= poly << (i - 10)
  }
  return ((data << 10) | rem) ^ 0b101010000010010
}

function writeFormatAndVersion(mat, fixed, version, maskId) {
  const n = mat.length
  const fmt = formatBits(maskId)
  const bit = (i) => ((fmt >>> i) & 1) === 1

  for (let i = 0; i <= 5; i++) {
    mat[8][i] = bit(14 - i)
    fixed[8][i] = true
  }
  mat[8][7] = bit(8); fixed[8][7] = true
  mat[8][8] = bit(7); fixed[8][8] = true
  mat[7][8] = bit(6); fixed[7][8] = true
  for (let i = 9; i <= 14; i++) {
    mat[14 - i][8] = bit(14 - i)
    fixed[14 - i][8] = true
  }

  for (let i = 0; i < 8; i++) {
    mat[8][n - 1 - i] = bit(i)
    fixed[8][n - 1 - i] = true
  }
  for (let i = 0; i < 7; i++) {
    mat[n - 1 - i][8] = bit(14 - i)
    fixed[n - 1 - i][8] = true
  }
  mat[n - 8][8] = true
  fixed[n - 8][8] = true

  if (version >= 7) {
    let rem = version << 12
    const vPoly = 0x1f25
    for (let i = 17; i >= 12; i--) {
      if ((rem >>> i) & 1) rem ^= vPoly << (i - 12)
    }
    const vInfo = (version << 12) | rem
    for (let i = 0; i < 18; i++) {
      const dark = ((vInfo >>> i) & 1) === 1
      const a = Math.floor(i / 3)
      const b = n - 11 + (i % 3)
      mat[a][b] = dark; fixed[a][b] = true
      mat[b][a] = dark; fixed[b][a] = true
    }
  }
}

const MASKS = [
  (r, c) => (r + c) % 2 === 0,
  (r) => r % 2 === 0,
  (_r, c) => c % 3 === 0,
  (r, c) => (r + c) % 3 === 0,
  (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0,
  (r, c) => ((r * c) % 2) + ((r * c) % 3) === 0,
  (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2 === 0,
  (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2 === 0,
]

function penaltyScore(mat) {
  const n = mat.length
  let score = 0
  for (let r = 0; r < n; r++) {
    let run = 1
    for (let c = 1; c < n; c++) {
      if (mat[r][c] === mat[r][c - 1]) run++
      else { if (run >= 5) score += 3 + (run - 5); run = 1 }
    }
    if (run >= 5) score += 3 + (run - 5)
  }
  for (let c = 0; c < n; c++) {
    let run = 1
    for (let r = 1; r < n; r++) {
      if (mat[r][c] === mat[r - 1][c]) run++
      else { if (run >= 5) score += 3 + (run - 5); run = 1 }
    }
    if (run >= 5) score += 3 + (run - 5)
  }
  for (let r = 0; r < n - 1; r++) {
    for (let c = 0; c < n - 1; c++) {
      const v = mat[r][c]
      if (v === mat[r][c + 1] && v === mat[r + 1][c] && v === mat[r + 1][c + 1]) score += 3
    }
  }
  return score
}

export function encodeQrMatrix(text) {
  const bytes = new TextEncoder().encode(String(text || ''))
  let spec = null
  for (let v = 1; v < VERSION_SPECS.length; v++) {
    const s = VERSION_SPECS[v]
    if (bytes.length + 2 <= s[1]) {
      spec = s
      break
    }
  }
  if (!spec) {
    spec = VERSION_SPECS[VERSION_SPECS.length - 1]
  }
  const [version, , , , , align] = spec
  const n = version * 4 + 17
  const dataCodewords = encodeBytesToCodewords(bytes.slice(0, spec[1] - 2), spec)
  const stream = buildFinalStream(dataCodewords, spec)
  const bitStream = []
  for (const byte of stream) {
    for (let b = 7; b >= 0; b--) bitStream.push(((byte >>> b) & 1) === 1)
  }

  let bestMat = null
  let bestPenalty = Infinity

  for (let maskId = 0; maskId < MASKS.length; maskId++) {
    const mat = Array.from({ length: n }, () => Array(n).fill(false))
    const fixed = Array.from({ length: n }, () => Array(n).fill(false))

    drawFinder(mat, fixed, 0, 0)
    drawFinder(mat, fixed, 0, n - 7)
    drawFinder(mat, fixed, n - 7, 0)

    for (let i = 8; i < n - 8; i++) {
      const dark = i % 2 === 0
      mat[6][i] = dark; fixed[6][i] = true
      mat[i][6] = dark; fixed[i][6] = true
    }

    for (const r of align) {
      for (const c of align) {
        if (fixed[r][c]) continue
        drawAlignment(mat, fixed, r, c)
      }
    }

    writeFormatAndVersion(mat, fixed, version, maskId)

    let bitIdx = 0
    let dirUp = true
    for (let col = n - 1; col >= 1; col -= 2) {
      if (col === 6) col--
      for (let step = 0; step < n; step++) {
        const r = dirUp ? n - 1 - step : step
        for (let dc = 0; dc < 2; dc++) {
          const c = col - dc
          if (fixed[r][c]) continue
          const rawBit = bitIdx < bitStream.length ? bitStream[bitIdx++] : false
          mat[r][c] = MASKS[maskId](r, c) ? !rawBit : rawBit
        }
      }
      dirUp = !dirUp
    }

    const p = penaltyScore(mat)
    if (p < bestPenalty) {
      bestPenalty = p
      bestMat = mat
    }
  }

  return { size: n, modules: bestMat }
}
