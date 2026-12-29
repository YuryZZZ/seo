FROM node:20-alpine
WORKDIR /app
RUN corepack enable
COPY package.json pnpm-workspace.yaml tsconfig.base.json ./
COPY apps ./apps
COPY packages ./packages
RUN pnpm install
RUN pnpm --filter @waterfall/media-worker build
EXPOSE 4000
CMD ["pnpm", "--filter", "@waterfall/media-worker", "start"]
