import type React from "react";

type StrokeIconProps = {
  readonly size?: number;
  readonly color?: string;
  readonly filled?: boolean;
};

export const VerifiedBadge: React.FC<{ readonly size?: number }> = ({ size = 16 }) => (
  <svg width={size} height={size} viewBox="0 0 20 20" fill="none">
    <circle cx="10" cy="10" r="8.5" fill="#0095F6" />
    <path
      d="M6.4 10.2l2.4 2.4 4.9-5.1"
      stroke="#FFFFFF"
      strokeWidth="2.1"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

export const CheckCircleIcon: React.FC<StrokeIconProps & { readonly checkColor?: string }> = ({
  size = 18,
  color = "#059669",
  checkColor,
}) => {
  const inner = checkColor ?? (color.toUpperCase() === "#FFFFFF" ? "#059669" : "#FFFFFF");
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none">
      <circle cx="10" cy="10" r="8.5" fill={color} />
      <path
        d="M6.3 10.2l2.3 2.3 5-5.1"
        stroke={inner}
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
};

export const HeartIcon: React.FC<StrokeIconProps> = ({
  size = 20,
  color = "#111318",
  filled = false,
}) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill={filled ? color : "none"}>
    <path
      d="M12 20.4l-1.3-1.2C5.4 14.5 2 11.4 2 7.5 2 4.5 4.4 2.2 7.4 2.2c1.7 0 3.3.8 4.6 2.1 1.3-1.3 2.9-2.1 4.6-2.1 3 0 5.4 2.3 5.4 5.3 0 3.9-3.4 7-8.7 11.7L12 20.4Z"
      stroke={color}
      strokeWidth="1.9"
      strokeLinejoin="round"
    />
  </svg>
);

export const CommentIcon: React.FC<StrokeIconProps> = ({ size = 20, color = "#111318" }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <path
      d="M20.6 11.8A8.6 8.6 0 1 1 8.1 4.1a8.6 8.6 0 0 1 12.5 7.7Z"
      stroke={color}
      strokeWidth="1.9"
      strokeLinejoin="round"
    />
    <path d="M18.3 17.6l2.4 3-3.7-1.1" stroke={color} strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

export const ShareIcon: React.FC<StrokeIconProps> = ({ size = 20, color = "#111318" }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <path d="M21 4L3 10.5l7.2 2.9L13.1 21 21 4Z" stroke={color} strokeWidth="1.8" strokeLinejoin="round" />
  </svg>
);

export const BookmarkIcon: React.FC<StrokeIconProps> = ({ size = 20, color = "#111318" }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <path d="M6 3.5h12v17l-6-4.2-6 4.2v-17Z" stroke={color} strokeWidth="1.9" strokeLinejoin="round" />
  </svg>
);

export const SearchIcon: React.FC<StrokeIconProps> = ({ size = 16, color = "#6E7480" }) => (
  <svg width={size} height={size} viewBox="0 0 20 20" fill="none">
    <circle cx="9" cy="9" r="5.8" stroke={color} strokeWidth="1.9" />
    <path d="M13.5 13.5L17 17" stroke={color} strokeWidth="1.9" strokeLinecap="round" />
  </svg>
);

export const PlusIcon: React.FC<StrokeIconProps> = ({ size = 16, color = "#FFFFFF" }) => (
  <svg width={size} height={size} viewBox="0 0 20 20" fill="none">
    <path d="M10 4v12M4 10h12" stroke={color} strokeWidth="2.1" strokeLinecap="round" />
  </svg>
);

export const LockIcon: React.FC<StrokeIconProps> = ({ size = 14, color = "#6E7480" }) => (
  <svg width={size} height={size} viewBox="0 0 20 20" fill="none">
    <rect x="4.5" y="9" width="11" height="8" rx="2" stroke={color} strokeWidth="1.7" />
    <path d="M7 9V6.8a3 3 0 0 1 6 0V9" stroke={color} strokeWidth="1.7" strokeLinecap="round" />
  </svg>
);

export const SparkleIcon: React.FC<StrokeIconProps> = ({ size = 16, color = "#6D28D9" }) => (
  <svg width={size} height={size} viewBox="0 0 20 20" fill="none">
    <path
      d="M10 2.5C10.7 6.8 13.2 9.3 17.5 10C13.2 10.7 10.7 13.2 10 17.5C9.3 13.2 6.8 10.7 2.5 10C6.8 9.3 9.3 6.8 10 2.5Z"
      fill={color}
    />
  </svg>
);

export const IosStatusIcons: React.FC<{ readonly color?: string }> = ({ color = "#111318" }) => (
  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
    <svg width="16" height="11" viewBox="0 0 16 11" fill={color}>
      <rect x="0" y="7" width="2.8" height="4" rx="0.8" />
      <rect x="4.2" y="5" width="2.8" height="6" rx="0.8" />
      <rect x="8.4" y="2.8" width="2.8" height="8.2" rx="0.8" />
      <rect x="12.6" y="0.6" width="2.8" height="10.4" rx="0.8" />
    </svg>
    <svg width="24" height="11" viewBox="0 0 24 11" fill="none">
      <rect x="0.7" y="0.7" width="19.6" height="9.6" rx="2.6" stroke={color} strokeWidth="1.2" opacity="0.5" />
      <rect x="2.4" y="2.4" width="15.2" height="6.2" rx="1.4" fill={color} />
      <rect x="21.5" y="3.4" width="1.8" height="4.2" rx="0.9" fill={color} opacity="0.5" />
    </svg>
  </div>
);

export const HoodieVectorGraphic: React.FC<{
  readonly width: number;
  readonly height: number;
}> = ({ width, height }) => (
  <svg width={width} height={height} viewBox="0 0 400 320" fill="none">
    <ellipse cx="200" cy="288" rx="108" ry="12" fill="rgba(17,19,24,0.08)" />
    <path
      d="M148 64L104 92L64 188L108 202L126 144V262H274V144L292 202L336 188L296 92L252 64C244 42 224 28 200 28C176 28 156 42 148 64Z"
      fill="#F7F5F0"
      stroke="#111318"
      strokeWidth="3.2"
      strokeLinejoin="round"
    />
    <path
      d="M162 66C166 86 182 98 200 98C218 98 234 86 238 66"
      stroke="#111318"
      strokeWidth="2.8"
      strokeLinecap="round"
    />
    <path d="M188 94L185 138M212 94L215 138" stroke="#555B66" strokeWidth="2.2" strokeLinecap="round" />
    <path
      d="M150 184H250L260 228H140L150 184Z"
      fill="#EFECE5"
      stroke="#111318"
      strokeWidth="2.4"
      strokeLinejoin="round"
    />
    <rect x="126" y="246" width="148" height="16" rx="3" fill="#EAE5DB" stroke="#111318" strokeWidth="2.6" />
    <line x1="69" y1="176" x2="112" y2="190" stroke="#111318" strokeWidth="2.6" />
    <line x1="331" y1="176" x2="288" y2="190" stroke="#111318" strokeWidth="2.6" />
    <text x="200" y="150" textAnchor="middle" fill="#555B66" fontSize="11" fontWeight="700" letterSpacing="2">
      NORTHLINE
    </text>
  </svg>
);
