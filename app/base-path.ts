// Prefix for files the site loads by URL (public/data/*.json). Next.js adds basePath to
// its own assets and to next/link, but not to fetch() or plain <a href> paths.
export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH || "";
