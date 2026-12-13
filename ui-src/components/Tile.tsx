import type {ReactNode} from 'react';

/**
 * A quick-settings tile: the control itself rather than a label with a switch
 * parked beside it. Filled means on, which is what makes state readable
 * without hunting for a toggle knob.
 */
export function Tile({
  label,
  detail,
  icon,
  on,
  busy,
  disabled,
  onToggle,
}: {
  label: string;
  detail?: string;
  icon: ReactNode;
  on: boolean;
  busy?: boolean;
  disabled?: boolean;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      className="tile"
      aria-pressed={on}
      aria-busy={busy || undefined}
      disabled={busy || disabled}
      onClick={onToggle}>
      <span className="tile-badge" aria-hidden="true">
        {icon}
      </span>
      <span className="tile-text">
        <b>{label}</b>
        {detail ? <span>{detail}</span> : null}
      </span>
    </button>
  );
}
