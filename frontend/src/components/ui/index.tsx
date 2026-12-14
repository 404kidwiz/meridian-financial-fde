import {
  useLayoutEffect,
  useRef,
  useId,
  type ReactNode,
  type ComponentProps,
} from "react";
import { ChevronDown, ChevronUp, BookOpen } from "lucide-react";
import { useState } from "react";
export function Mark() {
  return (
    <svg className="mark" viewBox="0 0 36 36" aria-hidden="true">
      <path
        fill="var(--color-brand)"
        d="M1 29 12.8 6h6.5L7.6 29zm10.5 0L23.3 6h5.8L35 29h-6.8l-3.3-13.1L18 29Z"
      />
    </svg>
  );
}
export function Button({
  className = "btn",
  ...props
}: ComponentProps<"button">) {
  return <button className={className} type="button" {...props} />;
}
export function Chip(props: ComponentProps<"button">) {
  return <Button className="secondary compact" {...props} />;
}
export function Badge({
  tone = "",
  children,
}: {
  tone?: string;
  children: ReactNode;
}) {
  return <span className={"pill " + tone}>{children}</span>;
}
export function Tooltip({
  text,
  children,
}: {
  text: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <span tabIndex={0} aria-describedby={id} className="tip">
      {children}
      <span id={id} role="tooltip">
        {text}
      </span>
    </span>
  );
}
export function Card({
  children,
  className = "",
  ...props
}: ComponentProps<"article">) {
  return (
    <article {...props} className={"card " + className}>
      {children}
    </article>
  );
}
export function Skeleton() {
  return (
    <div className="stack" role="status">
      <span className="sr">Loading details</span>
      <div className="skeleton" />
      <div className="skeleton" />
      <div className="skeleton" />
    </div>
  );
}
export function Dialog({
  title,
  children,
  onClose,
  className = "modal",
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  className?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={className}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      {children}
    </dialog>
  );
}
export function Sources({
  items = [],
  assumptions = [],
  children,
}: {
  items?: string[];
  assumptions?: string[];
  children?: ReactNode;
}) {
  const [open, set] = useState(false);
  if (!items.length && !assumptions.length && !children) return null;
  return (
    <div className="sources">
      <button
        type="button"
        className="link"
        aria-expanded={open}
        onClick={() => set(!open)}
      >
        <BookOpen />
        Sources{open ? <ChevronUp /> : <ChevronDown />}
      </button>
      <span>
        {items.map((v, i) => (
          <span key={i}>
            {i ? " · " : ""}
            {/^([A-Z]+-)/.test(v) ? <code>{v}</code> : v}
          </span>
        ))}
      </span>
      {open && (
        <div className="source-details">
          {assumptions.map((a) => (
            <p key={a}>{a}</p>
          ))}
          {children ||
            (!assumptions.length && (
              <p>Verified against the listed records for this account.</p>
            ))}
        </div>
      )}
    </div>
  );
}
