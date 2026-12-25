/** @type {import('next').NextConfig} */
const apiServer = (process.env.API_SERVER_URL || process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

const nextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiServer}/:path*` }];
  },
};

export default nextConfig;
