import { useId } from 'react'
import { AudioLines, LockKeyhole, ScanLine } from 'lucide-react'

export default function ShieldVisual({ compact = false }) {
  const key = useId()
  return <div className={`shield-visual ${compact ? 'shield-compact' : ''}`} aria-hidden="true">
    <svg viewBox="0 0 620 500" fill="none">
      <defs>
        <pattern id={`${key}grid`} x="22" y="18" width="30" height="30" patternUnits="userSpaceOnUse">
          <path d="M 0 30 V 0 H 30" stroke="#54769a" strokeOpacity=".23" strokeWidth=".8" />
        </pattern>
        <radialGradient id={`${key}fade`}>
          <stop offset=".25" stopColor="white" /><stop offset="1" stopColor="white" stopOpacity="0" />
        </radialGradient>
        <mask id={`${key}mask`}><rect width="620" height="500" fill={`url(#${key}fade)`} /></mask>
        <radialGradient id={`${key}halo`}>
          <stop offset="0" stopColor="#14bb9d" stopOpacity=".34" />
          <stop offset=".61" stopColor="#0d6796" stopOpacity=".19" />
          <stop offset="1" stopColor="#14203a" stopOpacity="0" />
        </radialGradient>
        <linearGradient id={`${key}shield`} x1="176" x2="423" y1="103" y2="367" gradientUnits="userSpaceOnUse">
          <stop stopColor="#206c69" /><stop offset=".54" stopColor="#123339" /><stop offset="1" stopColor="#081625" />
        </linearGradient>
        <linearGradient id={`${key}rim`} x1="232" y1="105" x2="389" y2="368" gradientUnits="userSpaceOnUse">
          <stop stopColor="#a6ffe5" /><stop offset=".42" stopColor="#39dabb" /><stop offset="1" stopColor="#146cac" />
        </linearGradient>
        <filter id={`${key}glow`} x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="4" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
      </defs>
      <rect width="620" height="500" fill={`url(#${key}halo)`} />
      <rect width="620" height="500" fill={`url(#${key}grid)`} mask={`url(#${key}mask)`} />
      <g className="shield-rings" stroke="#4cb7c5" strokeWidth="1">
        <circle cx="310" cy="244" r="93" strokeOpacity=".26" />
        <circle cx="310" cy="244" r="145" strokeOpacity=".32" />
        <circle cx="310" cy="244" r="180" strokeOpacity=".3" strokeDasharray="2 8" />
        <circle cx="310" cy="244" r="213" strokeOpacity=".16" />
        <path d="M155 141A186 186 0 0 1 222 78M477 324A186 186 0 0 1 422 392M122 244H88m407 0h40M310 60V28m0 401v32" strokeOpacity=".68" />
      </g>
      <g stroke="#59c2d0" strokeOpacity=".42" strokeWidth="1.1">
        <path d="M77 131h61l31 31h41M447 157h44l32-33h36 M109 350h55l42-42h32m171 12h41l40 45h60" />
        <path d="M99 213h27l25 24h45m250 12h28l33 28h39" strokeDasharray="4 5" />
      </g>
      <g fill="#75f5d6" filter={`url(#${key}glow)`}>
        <circle className="visual-particle" cx="77" cy="131" r="3" />
        <circle className="visual-particle particle-delay" cx="169" cy="162" r="2.5" />
        <circle className="visual-particle" cx="523" cy="124" r="2.5" />
        <circle className="visual-particle particle-delay" cx="109" cy="350" r="2.5" />
        <circle className="visual-particle" cx="490" cy="365" r="3" />
        <circle className="visual-particle particle-delay" cx="464" cy="226" r="2.3" />
      </g>
      <g className="shield-core">
        <path d="M312 111c42 25 83 35 118 38v83c0 68-44 117-118 150-75-33-119-82-119-150v-83c37-4 78-14 119-38Z"
          fill="#080f23" stroke="#206b9b" strokeWidth="2" transform="translate(12 10)" />
        <path d="M312 105c43 25 81 34 116 38v85c0 67-43 116-116 148-75-32-118-81-118-148v-85c38-4 78-14 118-38Z"
          fill={`url(#${key}shield)`} stroke={`url(#${key}rim)`} strokeWidth="2.5" />
        <path d="M312 124c37 22 73 31 98 35v68c0 58-36 101-98 130-64-29-101-72-101-130v-68c29-3 65-13 101-35Z"
          stroke="#80f3c7" strokeOpacity=".4" strokeWidth="1.2" />
        <path d="M312 127v224" stroke="#80f3c7" strokeOpacity=".15" />
        <path d="m266 236 30 30 60-66" stroke="#8affe0" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" filter={`url(#${key}glow)`} />
      </g>
    </svg>
    {!compact && <div className="shield-markers">
      <span className="shield-marker marker-scan"><ScanLine size={21} /></span>
      <span className="shield-marker marker-audio"><AudioLines size={21} /></span>
      <span className="shield-marker marker-lock"><LockKeyhole size={19} /></span>
    </div>}
  </div>
}
