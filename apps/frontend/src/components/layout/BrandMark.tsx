// The mark of the application: an alarm trace inside a rounded square. It is
// decorative; the name beside it carries the meaning.

interface BrandMarkProps {
  size?: number;
}

export function BrandMark({ size = 28 }: BrandMarkProps) {
  return (
    <svg
      className="brand-mark"
      width={size}
      height={size}
      viewBox="0 0 32 32"
      aria-hidden="true"
      focusable="false"
    >
      <rect className="brand-mark__plate" width="32" height="32" rx="8" />
      <path
        className="brand-mark__trace"
        d="M6 20.5h4.5l3-10 3.5 13 2.5-7h6.5"
        fill="none"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle className="brand-mark__lamp" cx="26" cy="16.5" r="2.2" />
    </svg>
  );
}
