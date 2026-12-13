import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Static Export for Cloudflare Pages Free ($0/mo, unlimited bandwidth, commercial use allowed)
  output: "export",
  images: {
    unoptimized: true,
  },
};

export default nextConfig;
