import '@fontsource-variable/hanken-grotesk'
import './styles.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import { App } from './App'
import { ErrorBoundary } from './components/ErrorBoundary'
import { readLook, showLook } from './look'
import { startAppTelemetry, watchForErrors } from './telemetry'

// This kind of router can ask before unsaved work is lost.
const router = createBrowserRouter([{ path: '*', element: <App /> }])

showLook(readLook())
startAppTelemetry()
watchForErrors()

createRoot(document.getElementById('root')!).render(
  <StrictMode><ErrorBoundary><RouterProvider router={router} /></ErrorBoundary></StrictMode>,
)
