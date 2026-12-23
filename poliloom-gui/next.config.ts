import type { NextConfig } from 'next'

const nextConfig: NextConfig = {
  output: 'standalone',
  compress: false,
  experimental: {
    turbopackDetectGlobalVirtualStore: true,
  },
}

export default nextConfig
