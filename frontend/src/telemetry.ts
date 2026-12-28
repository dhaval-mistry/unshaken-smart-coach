/** This app's names for the shared logging library in `libs/telemetry-web`. */
import { startTelemetry, type Settings } from 'simple-telemetry-web'

export { recordError, safePath, startRequest, watchForErrors } from 'simple-telemetry-web'

/** `processors` is only used by tests. */
export function startAppTelemetry(processors?: Settings['processors']) {
  startTelemetry({
    service: 'unshaken-app',
    scope: 'unshaken.app',
    // 401 only means "not signed in", which every new visitor gets.
    // 404 here only means "no workout in progress".
    isNormal: (route, status) => status === 401 || (status === 404 && route === '/workout-sessions/active'),
    processors,
  })
}
