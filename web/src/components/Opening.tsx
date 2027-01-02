import * as React from 'react'

const stations = [
  { x: -188, y: 116, delay: 560 },
  { x: -15, y: 98, delay: 1000 },
  { x: 174, y: 63, delay: 1450 },
]
const legs = [
  'M-510 202 L-418 185 -389 168 -331 163 -296 134 -248 141 -207 115 -188 116',
  'M-188 116 L-148 112 -119 88 -76 97 -42 94 -15 98',
  'M-15 98 L18 91 45 103 91 95 115 70 151 74 174 63',
  'M174 63 L208 45 240 47 278 5 316 -17 364 -15 390 -54 480 -94',
]
const timings = [
  [110, 450],
  [560, 440],
  [1000, 450],
  [1450, 355],
]

export default function Opening() {
  return (
    <React.Fragment>
      <section className="opening" aria-label="正在打开调查工作台">
        <div className="openingField" aria-hidden="true">
          <canvas />
          <div className="openingGrid" />
        </div>
        <div className="openingCenter">
          <svg className="dial" viewBox="-260 -260 520 520" aria-hidden="true">
            <circle r="225" stroke="currentColor" opacity=".19" />
            <circle r="211" stroke="currentColor" opacity=".2" />
            <g className="ticks">
              {Array.from({ length: 144 }, (_, i) => (
                <path
                  key={i}
                  transform={'rotate(' + i * 2.5 + ')'}
                  d={'M0 -224V' + (i % 12 === 0 ? -211 : i % 3 === 0 ? -217 : -221)}
                  stroke="currentColor"
                  strokeWidth={i % 12 === 0 ? 1.6 : 1}
                  opacity={i % 12 === 0 ? 0.84 : 0.48}
                />
              ))}
            </g>
            <path
              className="dialArc"
              d="M0 -225 A225 225 0 0 1 225 0"
              stroke="var(--lime)"
              strokeWidth="2"
              opacity=".7"
              pathLength="1"
            />
            <g fill="var(--lime)">
              <path d="M0 -237L-6 -217 0 -220 6 -217Z" />
              <circle cx="225" cy="0" r="3" />
            </g>
            <text x="0" y="-244" textAnchor="middle" fill="currentColor" fontSize="12">
              N
            </text>
            <path d="M-259 0H-200 M200 0H259 M0 205V240" stroke="currentColor" opacity=".46" />
          </svg>
          <svg className="openingRoute" viewBox="-520 -260 1040 520" aria-hidden="true">
            <defs>
              <linearGradient id="surveyEdges">
                <stop stopColor="white" stopOpacity="0" />
                <stop offset=".28" stopColor="white" />
                <stop offset=".72" stopColor="white" />
                <stop offset="1" stopColor="white" stopOpacity="0" />
              </linearGradient>
              <mask id="surveyMask" maskUnits="userSpaceOnUse" x="-520" y="-260" width="1040" height="520">
                <rect x="-520" y="-260" width="1040" height="520" fill="url(#surveyEdges)" />
              </mask>
            </defs>
            <g mask="url(#surveyMask)" fill="none" strokeLinejoin="round" strokeLinecap="round">
              {legs.map((d, i) => (
                <path
                  d={d}
                  key={i}
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeDasharray="3 6"
                  opacity=".28"
                />
              ))}
              {legs.map((d, i) => (
                <path
                  key={i}
                  d={d}
                  className="sweep"
                  pathLength="1"
                  stroke="var(--lime)"
                  strokeWidth="2.6"
                  style={{ animationDelay: timings[i][0] + 'ms', animationDuration: timings[i][1] + 'ms' }}
                />
              ))}
            </g>
            {stations.map(({ x, y, delay }, i) => (
              <g key={i} transform={'translate(' + x + ' ' + y + ')'}>
                <g className="surveyPoint" style={{ animationDelay: delay + 'ms' }}>
                  <circle r="12" fill="var(--ink)" stroke="var(--lime)" strokeWidth="1.5" />
                  <circle r="5.2" fill="var(--lime)" />
                  <text y="36" textAnchor="middle" fill="currentColor" fontSize="15" letterSpacing="1">
                    0{i + 1}
                  </text>
                </g>
                <circle
                  className="surveyEcho"
                  style={{ animationDelay: delay + 'ms' }}
                  r="12"
                  fill="none"
                  stroke="var(--lime)"
                  strokeWidth="1.6"
                />
              </g>
            ))}
          </svg>
          <div className="openingBrand">
            <svg viewBox="0 0 88 77" aria-hidden="true">
              {[0, 19, 38].map((y, i) => (
                <path
                  key={y}
                  d={'M5 ' + (29 + y) + 'L44 ' + (7 + y) + 'L83 ' + (29 + y)}
                  style={{ animationDelay: 100 + (2 - i) * 105 + 'ms' }}
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="10"
                />
              ))}
            </svg>
            <strong>STRATAWARD</strong>
            <span>野外地质工作台</span>
          </div>
        </div>
        <div className="openingFoot">
          <div role="status">
            <i />
            正在打开调查工作台…
          </div>
        </div>
      </section>
    </React.Fragment>
  )
}
