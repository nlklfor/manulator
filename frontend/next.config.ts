import type { NextConfig } from "next";
import path from "path";

// The dev server only serves its scripts to pages opened at localhost. When the app is opened at
// another address (FRONTEND_URL in the .env next to docker-compose.yml), allow that host too,
// or the page loads without its scripts and buttons such as Log in do nothing
const frontendHost = process.env.FRONTEND_URL
  ? new URL(process.env.FRONTEND_URL).hostname
  : undefined;

const nextConfig: NextConfig = {
  turbopack: {
    root: path.join(__dirname),
  },
  allowedDevOrigins: frontendHost ? [frontendHost] : [],
};

export default nextConfig;
