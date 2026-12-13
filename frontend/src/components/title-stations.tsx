import type { ReactNode } from "react";
import type { TitleScene } from "./page-scenes";
import { Agent, Bars, Plate, Tests } from "./iso-primitives";
import styles from "./scenes.module.css";

const top = "var(--iso-top)";
const paper = "var(--iso-face)";
const side = "var(--iso-side)";
const line = "var(--iso-line)";
const ink = "var(--iso-strong)";
const fine = "var(--iso-detail)";
const accent = "var(--iso-accent)";
const tint = "color-mix(in srgb, var(--iso-accent) 16%, var(--iso-face))";

function Face({
  name,
  x,
  y,
  w,
  h,
  d = 5,
  fill = top,
  children,
}: {
  name: string;
  x: number;
  y: number;
  w: number;
  h: number;
  d?: number;
  fill?: string;
  children?: ReactNode;
}) {
  return (
    <g data-piece-id={name}>
      <g transform={"matrix(1 -.5 0 1 " + x + " " + y + ")"}>
        <path
          d={"M0 0l-" + d + " -" + d + "h" + w + "l" + d + " " + d + "Z"}
          fill={paper}
        />
        <path
          d={"M0 0l-" + d + " -" + d + "v" + h + "l" + d + " " + d + "Z"}
          fill={side}
        />
        <rect width={w} height={h} fill={fill} />
        {children}
      </g>
    </g>
  );
}

function Deck({ name, r = 85 }: { name: string; r?: number }) {
  return (
    <g data-piece-id={name}>
      <Plate y={3} r={r} h={8} />
    </g>
  );
}

function Circuit({ path }: { path: string }) {
  return (
    <g>
      <path d={path} stroke={fine} strokeDasharray="2 4" />
      <path
        d={path}
        stroke={accent}
        strokeWidth="2.5"
        strokeDasharray="10 90"
        pathLength="100"
        className={styles.route}
      />
    </g>
  );
}

export function FieldGuide({ children }: { children: ReactNode }) {
  return (
    <g strokeWidth="1.75">
      <g data-piece-id="Reference book">
        <path d="M-112 0 0-56 112 0V12L3 67Q0 69-4 67L-112 12Z" fill={side} />
        <path d="m-112 0 112 56 112-56" />
        <path d="m-110 6 106 53m9 0 105-53" stroke={fine} />
      </g>
      <g data-piece-id="Reading list">
        <path d="M-108-5 0-59Q32-52 52-29L-52 23Q-73 5-108-5Z" fill={paper} />
        <g transform="matrix(1 -.5 1 .5 -89 -4)" stroke={line} strokeWidth="2">
          <path d="M0 0h29" stroke={accent} strokeWidth="4" />
          <path d="M0 10h52M0 18h46M0 26h22" />
        </g>
      </g>
      <g data-piece-id="Current chapter">
        <path d="M-52 23 52-29Q84-24 108-5L0 49Q-20 30-52 23Z" fill={top} />
        <path d="M-46 24 54-26M-2 42 96-7" stroke={fine} />
      </g>
      <g data-piece-id="Bookmark">
        <path
          d="M27 27 41 20 58 28V46L51 39 44 51V36Z"
          stroke={accent}
          fill={tint}
        />
      </g>
      <g transform="translate(22 -23) scale(.7)" strokeWidth="2.2">
        {children}
      </g>
    </g>
  );
}

function Sandbox() {
  return (
    <g>
      <g data-piece-id="Session boundary">
        <Plate r={96} y={-2} h={11} face={paper} />
        <Circuit path="M-80-2 0 38 80-2 0-42Z" />
        <path d="M-38 33l22 11" stroke={fine} />
      </g>
      <g data-piece-id="Private workspace">
        <Plate r={56} y={-54} h={52} face={tint} />
        <g transform="matrix(1 .5 0 1 -56 -54)">
          <rect x="6" y="7" width="44" height="38" rx="2" fill={paper} />
          <path d="M6 16h44" stroke={fine} />
          <path d="M11 11.5h3m4 0h3" stroke={accent} strokeWidth="2" />
          <path d="m15 23 8 7-8 7" stroke={ink} strokeWidth="2.5" />
          <path
            className={styles.caret}
            d="M28 37h11"
            stroke={accent}
            strokeWidth="2.5"
          />
        </g>
        <g transform="matrix(1 -.5 0 1 0 -26)">
          <path d="M10 12h36M10 18h36M10 24h36" stroke={fine} />
          <circle cx="43" cy="39" r="2.5" stroke="none" fill={accent} />
        </g>
      </g>
      <g data-piece-id="Resource limits">
        <g className={styles.lid}>
          <Plate r={58} y={-64} h={8} />
          <g transform="matrix(1 -.5 1 .5 0 -64)">
            <path
              d="M-21-13v-8h8M13-21h8v8M21 13v8h-8M-13 21h-8v-8"
              stroke={fine}
            />
            <path
              d="M-9-7l-7 7 7 7M9-7l7 7-7 7M4-11-4 11"
              stroke={accent}
              strokeWidth="2.5"
            />
          </g>
        </g>
      </g>
      <Face name="Access control" x={20} y={9} w={36} h={26} d={10} fill={tint}>
        <g transform="matrix(1 0 1 1 -5 -5)" fill={ink} stroke="none">
          <circle cx="9" r="3.2" />
          <circle cx="27" r="3.2" />
        </g>
        <path d="M4-5v-9a9 9 0 0 1 18 0v9" stroke={ink} strokeWidth="5.5" />
        <path d="M4-5v-9a9 9 0 0 1 18 0v9" stroke={paper} strokeWidth="2.5" />
        <path d="M16.5 13a3.5 3.5 0 1 1 3 0l1 6h-5Z" stroke="none" fill={ink} />
      </Face>
    </g>
  );
}

function Docker() {
  return (
    <g>
      <g data-piece-id="Docker host">
        <path d="M-96 8 30-55 96-22-30 41Z" fill={paper} />
        <path d="M-96 8-30 41-24 59-78 32Z" fill={side} />
        <path d="M-30 41 96-22 78 8-24 59Z" fill={tint} />
        <path d="M-15 43 48 11.5m8-4 20-10" stroke={line} />
        <path
          d="M-74 39l18 9m7 3 15 7m26 0 23-11.5m8-4 40-20"
          stroke={accent}
        />
      </g>
      {(
        [
          ["Base image", -55, -4],
          ["Dependencies", -17, -23],
          ["Runtime", 21, -42],
          ["Working directory", -27, 10],
          ["Container", 11, -9],
          ["Disposable session", -17, -48],
        ] as const
      ).map(([name, x, y], index) => (
        <Face
          key={name}
          name={name}
          x={x}
          y={y}
          w={36}
          h={24}
          d={26}
          fill={index === 5 ? tint : top}
        >
          <path
            d="M6 5v12m6-12v12m6-12v12m6-12v12m6-12v12"
            stroke={index === 5 ? accent : fine}
          />
          <path d="M4 20h28" stroke={line} />
        </Face>
      ))}
    </g>
  );
}

function Remote() {
  return (
    <g>
      <g data-piece-id="Remote sandbox service">
        <g transform="matrix(1 -.5 0 1 -22 -50)">
          <path
            d="M4 46C-22 46-23 15 1 14Q5-10 31-8 48-8 52 8Q80 1 80 24 85 46 61 46Z"
            fill={side}
          />
          <path
            d="M11 53C-15 53-16 22 8 21Q12-3 38-1 55-1 59 15Q87 8 87 31 92 53 68 53Z"
            fill={top}
          />
          <path
            d="M23 23 39 15 55 23 39 31ZM23 23v15l16 8 16-8V23M39 31v15"
            fill={tint}
            stroke={accent}
            strokeWidth="2"
          />
        </g>
      </g>
      <Circuit path="M-62-1 0 30 62-1" />
      {[-1, 1].map((s) => (
        <g
          key={s}
          data-piece-id={s === -1 ? "Worker request" : "Remote session"}
        >
          <Plate r={31} y={-19} x={62 * s} h={18} />
          <path
            transform={"translate(" + 62 * s + " -19)"}
            d="m-12 0 12-6 12 6-12 6Z"
            fill={tint}
            stroke={accent}
          />
        </g>
      ))}
      <g data-piece-id="Session endpoint">
        <Plate r={25} y={27} h={14} />
        <ellipse cy={27} rx={10} ry={5} fill={accent} stroke="none" />
      </g>
    </g>
  );
}

function Processor({ y }: { y: number }) {
  return (
    <g data-piece-id="Worker dependencies" transform={`translate(0 ${y})`}>
      <g transform="matrix(1 -.5 1 .5 0 0)">
        {[-1, 1].map((s) => (
          <g key={s} transform={`scale(${s})`}>
            <path d="M16-7h8m-8 14h8M-9 12v7M0 12v7M9 12v7" strokeWidth="1.8" />
            <path d="M24-7h5v-10h8M24 7h5v10h8" stroke={fine} strokeWidth="1" />
            <path d="M-37 18v7h7M30 25h7v-7" stroke={fine} />
            <Circuit path="M16 0H34" />
            <circle cx="34" r="2.4" fill={top} stroke={accent} />
          </g>
        ))}
      </g>
      <path d="M-28-2v4l24 12 32-16v-4Z" fill={side} />
      <path d="M-28-2v4l24 12v-4Z" fill={paper} />
      <g transform="matrix(1 -.5 1 .5 0 -4)">
        <rect x="-16" y="-12" width="32" height="24" rx="1.2" fill={tint} />
        <rect
          x="-8"
          y="-6"
          width="16"
          height="12"
          fill={accent}
          stroke="none"
        />
        <path
          className={styles.signal}
          d="M-4 0h8"
          stroke={top}
          strokeWidth="2"
        />
      </g>
    </g>
  );
}

function ObjectStore() {
  return (
    <g>
      <Deck name="Private bucket" r={96} />
      <Circuit path="M-78 4 -6 40 78 -2" />
      <g transform="translate(-22 -3)">
        {["Original uploads", "Export archives", "Storage checks"].map(
          (label, i) => (
            <g data-piece-id={label} key={label}>
              <g transform={`translate(0 ${-20 * (i + 1)})`}>
                <path
                  d="M-40 0a40 20 0 0 0 80 0v20a40 20 0 0 1-80 0Z"
                  fill={paper}
                />
                <path
                  d="M-40 0a40 20 0 0 0 16 16v20a40 20 0 0 1-16-16Z"
                  fill={side}
                  stroke={line}
                />
                <ellipse rx="40" ry="20" fill={top} />
                <path
                  d="M-17 28a40 20 0 0 0 21 1.9"
                  stroke={fine}
                  strokeWidth="1.8"
                />
                <circle
                  cx="-32"
                  cy="22"
                  r="2.5"
                  fill={accent}
                  stroke="none"
                  className={styles.signal}
                  style={{ animationDelay: -i * 1.1 + "s" }}
                />
              </g>
            </g>
          ),
        )}
        <g data-piece-id="File contents">
          <ellipse
            cy="-60"
            rx="31"
            ry="15.5"
            stroke={fine}
            strokeDasharray="3 4"
          />
          <Plate r={18} y={-80} h={20} face={tint} />
          <path d="M-9-84.5 9-75.5v8" stroke={accent} strokeWidth="2.5" />
        </g>
      </g>
      <Face name="Verified copy" x={12} y={-22} w={56} h={62} d={6}>
        <path d="M10 12h19M10 22h36M10 30h26" stroke={ink} strokeWidth="1.9" />
        <path d="M10 42h12m-12 7h7" stroke={fine} />
        <circle cx="39" cy="46" r="10" fill={tint} stroke={accent} />
        <path d="m34 46 3 3 7-7" stroke={accent} strokeWidth="2.6" />
      </Face>
    </g>
  );
}

function Rack({ history }: { history?: boolean }) {
  const width = 84,
    depth = 60,
    height = 20;
  const halfSpan = (width + depth) / 4;
  const frontX = (depth - width) / 2;
  const frontY = 3 + halfSpan - height;
  return (
    <g className={styles.rack}>
      <Deck name={history ? "Run archive" : "Worker pool"} r={94} />
      {["Queued", "Running", "Completed"].map((state, i) => (
        <Face
          key={state}
          name={
            history
              ? state + " runs"
              : ["File inspection", "Test execution", "Scoring"][i]
          }
          x={frontX}
          y={frontY - i * height}
          w={width}
          h={height}
          d={depth}
          fill={i === 1 ? tint : top}
        >
          <path
            transform="matrix(1 1 0 1 -48 -42.5)"
            d="M0 0v9M6 0v9M12 0v9M18 0v9M24 0v9M30 0v9M36 0v9"
            stroke={line}
          />
          <path d="M9 7h29M9 13h17" stroke={ink} strokeWidth="1.7" />
          {history ? (
            <path d="M56 7h19v6H56Z" fill={side} />
          ) : (
            <g stroke="none">
              <circle cx="59" cy="10" r="2" fill={line} />
              <circle
                cx="70"
                cy="10"
                r="3.5"
                fill={accent}
                className={styles.signal}
                style={{ animationDelay: -i * 1.1 + "s" }}
              />
            </g>
          )}
        </Face>
      ))}
      {history ? (
        <g data-piece-id="Run timestamps">
          <g transform="matrix(1 -.5 0 1 44 -7)">
            <circle r="26" cx="-6" cy="-6" fill={side} />
            <circle r="26" fill={paper} />
            <path d="M0-19v3M19 0h-3M0 19v-3M-19 0h3" strokeWidth="2" />
            <path d="M0-13V0l11 6" stroke={accent} strokeWidth="2.8" />
          </g>
        </g>
      ) : (
        <Processor y={frontY - 2 * height - halfSpan} />
      )}
    </g>
  );
}

function Suites() {
  return (
    <g>
      <Deck name="Test harness" r={90} />
      {["Input fixture", "Expected output", "Blocking case"].map((label, i) => (
        <Face
          key={label}
          name={label}
          x={-48 + 30 * i}
          y={-25 - 15 * i}
          w={26}
          h={47}
          d={12}
          fill={i === 1 ? tint : top}
        >
          <path d="M5 32h16m-16 7h10" stroke={line} />
          {i === 2 ? (
            <path d="M13 8v10m0 5v1" stroke={ink} strokeWidth="3.2" />
          ) : (
            <path
              d="m5 17 6 5 10-13"
              pathLength={1}
              className={styles.draw}
              strokeWidth="3"
              stroke={accent}
            />
          )}
        </Face>
      ))}
      <Face name="Test runner" x={-5} y={29} w={80} h={13} d={15}>
        <path d="M5 6.5h49" stroke={fine} strokeWidth="3" />
        <path
          d="M5 6.5h36"
          stroke={accent}
          strokeWidth="3"
          pathLength={1}
          className={styles.draw}
        />
        <path d="M69 3v7l7-3.5Z" fill={accent} stroke="none" />
      </Face>
    </g>
  );
}

function Judges() {
  return (
    <g>
      <g data-piece-id="Scoring mode">
        <Plate r={37} y={19} h={10} />
        <Plate r={9} y={-56} h={75} face={tint} />
        <circle cy="-60" r={7} fill={accent} stroke={paper} />
      </g>
      <g className={styles.balance}>
        <path
          data-piece-id="Compare reasoning"
          d="M-70-25 70-95"
          strokeWidth="3"
        />
        {[-1, 1].map((s) => (
          <g
            key={s}
            data-piece-id={
              s === -1 ? "Judge instructions" : "Criterion evidence"
            }
          >
            <g transform={"translate(" + s * 61 + " " + (-60 - s * 30.5) + ")"}>
              <path d="M-30 55 0 0 30 55M0 0v40" stroke={line} />
              <circle r="3.5" fill={paper} stroke={ink} />
              <Plate r={30} y={55} h={5} face={tint} />
              <Plate r={14} y={48} h={7} face={paper} />
            </g>
          </g>
        ))}
      </g>
    </g>
  );
}

function Calendar({ schedule }: { schedule: boolean }) {
  return (
    <g>
      <g data-piece-id="Assignment planner">
        <path d="M-80 12 20-38 80-8V-2L-20 48-80 18Z" fill={side} />
        <path d="M-80 12 20-38 80-8-20 42Z" fill={paper} />
        <path d="M-20 42v6" />
      </g>
      <Face
        name={schedule ? "Assignment deadline" : "Assignment list"}
        x={-36}
        y={-30}
        w={98}
        h={65}
        d={13}
      >
        <path d="M1 1h96v14H1Z" fill={tint} stroke="none" />
        {[13, 38, 62, 85].map((x) => (
          <path
            key={x}
            d={"M" + x + " 7v-9q0-12-8-12-5 0-5 3"}
            stroke={ink}
            strokeWidth="2.7"
          />
        ))}
        {schedule ? (
          <g>
            <path
              d="M10 22H88V57H10ZM10 34H88M10 46H88M26 22v35M42 22v35M58 22v35M74 22v35"
              stroke={fine}
            />
            <rect
              x={42}
              y={34}
              width={16}
              height={12}
              fill={accent}
              stroke="none"
              className={styles.signal}
            />
          </g>
        ) : (
          [24, 38, 52].map((y, i) => (
            <g key={y} transform={"translate(10 " + y + ")"}>
              <rect width="8" height="8" y="-4" fill={i === 2 ? side : tint} />
              <path
                d="M16 0h42m9 0h9"
                strokeWidth="2"
                stroke={i === 0 ? accent : line}
              />
            </g>
          ))
        )}
      </Face>
      {schedule ? (
        <Face
          name="Late penalty"
          x={22}
          y={12}
          w={32}
          h={21}
          d={15}
          fill={tint}
        >
          <path d="M9 10.5h14" stroke={accent} strokeWidth="2.5" />
        </Face>
      ) : (
        <g
          data-piece-id="Question sheets"
          transform="translate(48 21) scale(.47)"
        >
          <Tests />
        </g>
      )}
    </g>
  );
}

function Lens() {
  return (
    <g data-piece-id="Find a match">
      <g transform="matrix(1 -.5 0 1 33 -20)">
        <path d="m17 17 29 29q4 9-6 9L10 24Z" fill={tint} />
        <circle r={30} cx={-5} cy={-5} fill={side} />
        <circle r={30} fill={top} />
        <circle r={22} fill={tint} stroke={accent} strokeWidth="2" />
        <path d="M-13-2a13 13 0 0 1 12-12" stroke={top} strokeWidth="4" />
      </g>
    </g>
  );
}

function Index({
  variant,
}: {
  variant: "portfolio" | "audit" | "catalog" | "search";
}) {
  if (variant === "catalog")
    return (
      <g>
        <Deck name="Library shelf" r={100} />
        {["Skills", "Workers", "Judges", "Plugins", "Connections"].map(
          (name, i) => (
            <Face
              name={name}
              key={name}
              w={16}
              h={54 + (i % 3) * 9}
              x={-27 + i * 20}
              y={-16 - i * 10 - (i % 3) * 9}
              d={42}
              fill={i === 2 ? tint : paper}
            >
              <path
                d="M3 8h10M3 14h10"
                stroke={i === 2 ? accent : line}
                strokeWidth="1.8"
              />
              <circle cx={8} cy={41 + (i % 3) * 9} r={3.5} fill={top} />
            </Face>
          ),
        )}
      </g>
    );
  return (
    <g>
      <Face
        name="Previous record"
        x={-62}
        y={-29}
        w={95}
        h={52}
        d={7}
        fill={side}
      />
      <Face
        name="Record details"
        x={-47}
        y={-22}
        w={98}
        h={59}
        d={7}
        fill={paper}
      >
        <rect x="9" y="10" width="31" height="38" fill={tint} />
        {variant === "portfolio" ? (
          <g>
            <circle cx="24" cy="23" r="8" fill={top} />
            <path d="M12 43v-4q12-14 25 0v4Z" fill={top} />
          </g>
        ) : (
          <path
            d="M14 20h19M14 28h12M14 36h17"
            strokeWidth="1.8"
            stroke={accent}
          />
        )}
        <path d="M49 13h37M49 22h26M49 32h35M49 41h16" strokeWidth="1.9" />
      </Face>
      {variant === "portfolio" ? (
        <g transform="translate(49 29) scale(.54)">
          <Bars />
        </g>
      ) : variant === "audit" ? (
        <g data-piece-id="Recorded action" transform="translate(33 18)">
          <Plate r={39} h={9} />
          <path
            d="M-20-4v-13q1-12 20-12t20 12v13q-2 9-20 9t-20-9Z"
            fill={side}
          />
          <ellipse cy="-17" rx="20" ry="10" fill={top} />
          <path
            d="M-8-17v-10q-19-22 8-24 27 2 8 24v10q-8 4-16 0Z"
            fill={tint}
          />
        </g>
      ) : (
        <Lens />
      )}
    </g>
  );
}

function Transfer({ send }: { send: boolean }) {
  return (
    <g>
      <Circuit path="M-82 5 4 48 88 6" />
      {send ? (
        <>
          <Face name="Delivery event" x={-51} y={-19} w={109} h={63} d={7}>
            <path d="M0 63 49 21Q54 16 60 21L109 63Z" fill={paper} />
            <path d="M0 0 50 38Q54 41 59 38L109 0Z" fill={tint} />
            <circle cx="54" cy="36" r="7" fill={accent} stroke={top} />
          </Face>
          <path
            data-piece-id="Outbound request"
            d="M-92-8l21-11m-17 21 23-12m-15 20 14-7"
            strokeWidth="2.5"
            stroke={accent}
          />
        </>
      ) : (
        <>
          {[-1, 1].map((s) => (
            <g key={s} data-piece-id={s === -1 ? "Import preview" : "Download"}>
              <Plate x={s * 54} r={42} h={14} />
              <Plate x={s * 54} r={35} h={3} y={-8} face={tint} />
              <path
                transform={"translate(" + s * 54 + " -10)"}
                d="M-16 0 0-8 16 0 0 8Z"
                fill={paper}
              />
            </g>
          ))}
          <Face name="Validated data file" x={-28} y={-51} w={50} h={55} d={5}>
            <path d="M7 9h36v37H7ZM7 21h36M7 33h36M19 9v37" stroke={line} />
            <path d="M8 10h34v10H8Z" fill={accent} stroke="none" />
          </Face>
          <path
            data-piece-id="Transfer direction"
            d="M-81-33l38-19m-13-2 13 2-4 13M76-54 38-35m4-13-4 13 13 2"
            stroke={accent}
            strokeWidth="2.2"
          />
        </>
      )}
    </g>
  );
}

function Decision({ rules }: { rules: boolean }) {
  return (
    <g>
      <Deck name={rules ? "Decision rules" : "Execution path"} r={90} />
      <Circuit
        path={
          rules
            ? "M-40 13 0 33 40 13M-20 23 10 8-18-6"
            : "M-56-5 -22 12 20-9 56 9"
        }
      />
      {rules ? (
        <>
          <Face name="Review condition" x={-64} y={-34} w={76} h={41} d={9}>
            <path
              d="M16 10 7 20l9 10m9-14h16m-16 8h16M51 10l9 10-9 10"
              stroke={accent}
              strokeWidth="2.5"
            />
          </Face>
          {[-1, 1].map((s) => (
            <g
              key={s}
              data-piece-id={s === -1 ? "Human review" : "Continue grading"}
            >
              <Plate
                r={22}
                x={40 * s}
                y={0}
                h={13}
                face={s === 1 ? tint : top}
              />
              <path
                transform={`matrix(1 -.5 1 .5 ${40 * s} 0)`}
                d={s === -1 ? "M-5-4v8M5-4v8" : "M-11 0l8 4 13-8"}
                strokeWidth="2.8"
                stroke={ink}
              />
            </g>
          ))}
        </>
      ) : (
        <>
          {["Submission", "Checks", "Judgment", "Result"].map((name, i) => (
            <g key={name} data-piece-id={name}>
              <Plate
                x={-58 + 39 * i}
                y={-28 - i * 11}
                r={19}
                h={31 + i * 11}
                face={i === 3 ? tint : top}
              />
              <ellipse
                cx={-58 + 39 * i}
                cy={-28 - i * 11}
                rx="6"
                ry="3"
                fill={accent}
                stroke="none"
              />
              <path
                d={"M" + (-53 + 39 * i) + " " + (-12 - i * 11) + "l8-4"}
                stroke={fine}
              />
            </g>
          ))}
          <Circuit path="M-58-28 -19-39 20-50 59-61" />
        </>
      )}
    </g>
  );
}

function Controls({ gateway }: { gateway: boolean }) {
  return (
    <g>
      <Deck name={gateway ? "Access gateway" : "Workspace"} r={98} />
      <Face
        name={gateway ? "Usage limits" : "Preferences"}
        x={-40}
        y={-26}
        w={92}
        h={55}
        d={37}
      >
        <path
          transform="matrix(1 1 0 1 -29 -18)"
          d="M0 0v30M5 0v30M10 0v30M15 0v30M20 0v30"
          stroke={fine}
        />
        <path
          transform="matrix(1 0 1 1 -25 -25)"
          d="M10 0h27M10 7h16"
          stroke={fine}
        />
        {gateway ? (
          <g>
            <path d="M16 41a30 30 0 0 1 60 0" stroke={side} strokeWidth="8" />
            <path
              d="M16 41a30 30 0 0 1 43-27"
              stroke={accent}
              strokeWidth="5"
            />
            <path
              d="M46 41 60 20"
              strokeWidth="3"
              stroke={ink}
              className={styles.needle}
            />
            <circle cx="46" cy="41" r="4" fill={ink} />
          </g>
        ) : (
          <g>
            <path
              d="M10 9h30v37H10ZM49 9h33v15H49ZM49 30h33v16H49Z"
              fill={tint}
            />
            <path d="M17 19h16M17 26h10M17 33h13" stroke={line} />
            <path d="M56 16h19M56 38h19" stroke={fine} />
            <circle cx="69" cy="16" r="3" fill={accent} stroke="none" />
            <circle cx="60" cy="38" r="3" fill={accent} stroke="none" />
          </g>
        )}
      </Face>
      <g data-piece-id={gateway ? "Key budget" : "Display controls"}>
        {[-1, 1].map((s) => (
          <g key={s} transform={`translate(${31 + s * 19} ${18.5 - s * 9.5})`}>
            <path d="M-13-10V0a13 6.5 0 0 0 26 0v-10Z" fill={side} />
            <ellipse cy="-10" rx={13} ry={6.5} fill={paper} />
            <path
              d={s === 1 ? "M0-10l8-4" : "M0-10l-8-4"}
              strokeWidth="2.5"
              stroke={accent}
            />
          </g>
        ))}
      </g>
    </g>
  );
}

function Package() {
  return (
    <g>
      <g data-piece-id="Submission package">
        <Plate y={-31} r={72} h={49} face={side} />
        <path
          d="M-72-31l-18-22 72-36 18 22ZM0-67l22-18 72 36-22 18Z"
          fill={paper}
        />
      </g>
      {["Source file", "Supporting document", "Attachment"].map((name, i) => (
        <Face
          key={name}
          name={name}
          x={-40 + i * 16}
          y={-61 + i * 7}
          w={51}
          h={49}
          d={4}
        >
          <path
            d="M8 9h17M8 17h31M8 25h28"
            strokeWidth="2"
            stroke={i === 2 ? accent : line}
          />
        </Face>
      ))}
      <g data-piece-id="Attempt">
        <path d="M-72-31 0 5 72-31V18L0 54-72 18Z" fill={paper} />
        <path d="M0 5 72-31V18L0 54Z" fill={side} />
        <g transform="matrix(1 .5 0 1 -49 8)">
          <rect width="31" height="18" fill={top} />
          <path d="M5 5v8M9 5v8M15 5v8M18 5v8M25 5v8" stroke={line} />
        </g>
        <path d="M0 5 72-31 94-14 22 22ZM0 5-72-31-94-14-22 22Z" fill={top} />
      </g>
    </g>
  );
}

function Medal() {
  return (
    <g>
      <Deck name="Ranking" r={78} />
      <g data-piece-id="Award ribbon">
        <path
          d="M-45-60-10-13 9-22-21-76ZM-10-19 21-83 46-72 9-12Z"
          fill={tint}
        />
        <path d="M-31-64-4-24 30-76" stroke={accent} strokeWidth="3" />
      </g>
      <g data-piece-id="Released scores" transform="matrix(1 -.5 0 1 8 -3)">
        <circle r={36} cx={-8} cy={-8} fill={side} />
        <circle r={36} fill={top} />
        <circle r={30} stroke={accent} strokeDasharray="3 4" />
        <path
          d="M0-22 7-7 23-5 11 6 14 21 0 14-14 21-11 6-23-5-7-7Z"
          fill={tint}
          stroke={accent}
          strokeWidth="2"
        />
      </g>
    </g>
  );
}

export function TitleStation({ scene }: { scene: TitleScene }) {
  switch (scene) {
    case "sandbox":
      return <Sandbox />;
    case "docker":
      return <Docker />;
    case "opensandbox":
      return <Remote />;
    case "storage":
      return <ObjectStore />;
    case "workers":
      return <Rack />;
    case "history":
      return <Rack history />;
    case "suites":
      return <Suites />;
    case "panel":
      return <Judges />;
    case "assignments":
    case "schedule":
      return <Calendar schedule={scene === "schedule"} />;
    case "catalog":
    case "audit":
    case "portfolio":
    case "search":
      return <Index variant={scene} />;
    case "dispatch":
    case "transfer":
      return <Transfer send={scene === "dispatch"} />;
    case "run":
    case "rules":
      return <Decision rules={scene === "rules"} />;
    case "gateway":
    case "workspace":
      return <Controls gateway={scene === "gateway"} />;
    case "pack":
      return <Package />;
    case "medal":
      return <Medal />;
    case "brief":
      return (
        <g>
          <Circuit path="M-65 4-8 33 74-8" />
          <g transform="translate(-37 -4) scale(.91)">
            <Agent label="Selected judge" />
          </g>
          <g transform="translate(32 18) scale(.78)">
            <Tests />
          </g>
        </g>
      );
  }
}
