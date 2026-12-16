/** @type {import('next').NextConfig} */

// GitHub Pages serves a project site under /<repo>/. The Pages workflow sets
// NEXT_PUBLIC_BASE_PATH=/mcp-index. Local builds leave it empty and serve from /.
const basePath = process.env.NEXT_PUBLIC_BASE_PATH || "";

const nextConfig = {
  output: "export",
  images: { unoptimized: true },
  trailingSlash: true,
  outputFileTracingRoot: process.cwd(),
  ...(basePath ? { basePath, assetPrefix: basePath } : {}),
};

export default nextConfig;
