import type React from "react";

export type IconProps = {
  readonly size?: number;
  readonly color?: string;
};

export const InstagramIcon: React.FC<IconProps> = ({ size = 24 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <defs>
      <linearGradient id="igGrad" x1="2" y1="22" x2="22" y2="2" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#F58529" />
        <stop offset="48%" stopColor="#DD2A7B" />
        <stop offset="100%" stopColor="#8134AF" />
      </linearGradient>
    </defs>
    <rect x="2" y="2" width="20" height="20" rx="6" fill="url(#igGrad)" />
    <rect x="5.5" y="5.5" width="13" height="13" rx="4" stroke="#FFFFFF" strokeWidth="1.8" />
    <circle cx="12" cy="12" r="3.1" stroke="#FFFFFF" strokeWidth="1.8" />
    <circle cx="16.2" cy="7.8" r="1.1" fill="#FFFFFF" />
  </svg>
);

export const ClaudeIcon: React.FC<IconProps> = ({ size = 24, color = "#D97757" }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    {[0, 30, 60, 90, 120, 150].map((deg) => (
      <rect
        key={deg}
        x="10.7"
        y="2.4"
        width="2.6"
        height="19.2"
        rx="1.3"
        fill={color}
        transform={`rotate(${deg} 12 12)`}
      />
    ))}
  </svg>
);

export const ChatGptIcon: React.FC<IconProps> = ({ size = 24, color = "#111318" }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <circle cx="12" cy="12" r="9.5" stroke={color} strokeWidth="1.7" opacity="0.16" />
    <path
      d="M12 5.2c2.2 0 4 1.5 4.4 3.6a4.5 4.5 0 0 1 1.6 6.8 4.4 4.4 0 0 1-5 2.7 4.5 4.5 0 0 1-6.5-1.9 4.5 4.5 0 0 1 1.1-6.9A4.4 4.4 0 0 1 12 5.2Z"
      stroke={color}
      strokeWidth="1.6"
      strokeLinejoin="round"
    />
    <path
      d="M12 8.2v7.6M8.7 10.1l6.6 3.8M15.3 10.1l-6.6 3.8"
      stroke={color}
      strokeWidth="1.5"
      strokeLinecap="round"
    />
  </svg>
);

export const GeminiIcon: React.FC<IconProps> = ({ size = 24 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <defs>
      <linearGradient id="gemGrad" x1="2" y1="2" x2="22" y2="22" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#2563EB" />
        <stop offset="55%" stopColor="#4F46E5" />
        <stop offset="100%" stopColor="#7C3AED" />
      </linearGradient>
    </defs>
    <path
      d="M12 2.5C12.8 8.2 15.8 11.2 21.5 12C15.8 12.8 12.8 15.8 12 21.5C11.2 15.8 8.2 12.8 2.5 12C8.2 11.2 11.2 8.2 12 2.5Z"
      fill="url(#gemGrad)"
    />
  </svg>
);

export const ShopifyIcon: React.FC<IconProps> = ({ size = 24 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <path d="M8.8 7.5C8.8 5.2 10.2 3.5 12 3.5C13.8 3.5 15.2 5.2 15.2 7.5" stroke="#5E8E3E" strokeWidth="1.7" strokeLinecap="round" />
    <path d="M5.2 7.2L17.4 6.2L19.6 19.6L4.4 20.5L5.2 7.2Z" fill="#95BF47" />
    <path d="M17.4 6.2L19.6 19.6L14.2 20L13.5 6.5L17.4 6.2Z" fill="#5E8E3E" />
    <path
      d="M12.6 11.2c-.8-.4-2.1-.3-2.2.6-.1.9 2.3 1.1 2.2 2.5-.1 1.4-1.6 1.8-2.9 1.4"
      stroke="#FFFFFF"
      strokeWidth="1.7"
      strokeLinecap="round"
    />
  </svg>
);

export const SlackIcon: React.FC<IconProps> = ({ size = 24 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <rect x="3" y="9.8" width="6.2" height="2.4" rx="1.2" fill="#36C5F0" />
    <circle cx="8" cy="7.6" r="1.2" fill="#36C5F0" />
    <rect x="9.8" y="3" width="2.4" height="6.2" rx="1.2" fill="#2EB67D" />
    <circle cx="14.4" cy="8" r="1.2" fill="#2EB67D" />
    <rect x="14.8" y="11.8" width="6.2" height="2.4" rx="1.2" fill="#ECB22E" />
    <circle cx="16" cy="16.4" r="1.2" fill="#ECB22E" />
    <rect x="11.8" y="14.8" width="2.4" height="6.2" rx="1.2" fill="#E01E5A" />
    <circle cx="9.6" cy="16" r="1.2" fill="#E01E5A" />
  </svg>
);

export const GorgiasIcon: React.FC<IconProps> = ({ size = 24 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <rect x="2.5" y="2.5" width="19" height="19" rx="5.5" fill="#1F5EFF" />
    <path d="M7 9.2h10a1.5 1.5 0 0 1 1.5 1.5v3.5a1.5 1.5 0 0 1-1.5 1.5h-4.5L9.5 18v-2.3H7a1.5 1.5 0 0 1-1.5-1.5v-3.5A1.5 1.5 0 0 1 7 9.2Z" fill="#FFFFFF" />
    <circle cx="9.7" cy="12.4" r="1" fill="#1F5EFF" />
    <circle cx="12" cy="12.4" r="1" fill="#1F5EFF" />
    <circle cx="14.3" cy="12.4" r="1" fill="#1F5EFF" />
  </svg>
);

export const KlaviyoIcon: React.FC<IconProps> = ({ size = 24, color = "#111318" }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <path d="M4 6.5h16l-4.2 5.5L20 17.5H4v-11Z" fill={color} />
  </svg>
);

export const LoopIcon: React.FC<IconProps> = ({ size = 24, color = "#059669" }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
    <path
      d="M7.5 16.5C4.9 16.5 3 14.6 3 12s1.9-4.5 4.5-4.5c2.9 0 4.5 4.5 9 4.5 2.6 0 4.5-1.9 4.5-4.5"
      stroke={color}
      strokeWidth="2.3"
      strokeLinecap="round"
    />
    <path
      d="M16.5 7.5c2.6 0 4.5 1.9 4.5 4.5s-1.9 4.5-4.5 4.5c-2.9 0-4.5-4.5-9-4.5"
      stroke="#111318"
      strokeWidth="2.3"
      strokeLinecap="round"
    />
  </svg>
);

export const ToolLogoByName: React.FC<{ readonly name: string; readonly size?: number }> = ({
  name,
  size = 20,
}) => {
  switch (name) {
    case "Instagram":
      return <InstagramIcon size={size} />;
    case "Claude":
      return <ClaudeIcon size={size} />;
    case "ChatGPT":
      return <ChatGptIcon size={size} />;
    case "Gemini":
      return <GeminiIcon size={size} />;
    case "Shopify":
      return <ShopifyIcon size={size} />;
    case "Slack":
      return <SlackIcon size={size} />;
    case "Gorgias":
      return <GorgiasIcon size={size} />;
    case "Klaviyo":
      return <KlaviyoIcon size={size} />;
    case "Loop":
      return <LoopIcon size={size} />;
    default:
      return null;
  }
};
