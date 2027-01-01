# syntax=docker/dockerfile:1.7
FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY . .
# Our logging library, from the "telemetry" folder named in the Compose file.
COPY --from=telemetry src /libs/telemetry-web/src
RUN npm run check && npm run build

# Caddy serves the built files and passes API calls to FastAPI.
FROM caddy:2.11.9@sha256:4851e54a46b206517c574821bb5cc67f170d2156041e9fbc4c9193b45e84a75b
COPY --from=build /app/dist /srv
# The update button reads this address to see which version is live.
ARG SOURCE_COMMIT=local-uncommitted
RUN echo "$SOURCE_COMMIT" >/srv/version.txt
