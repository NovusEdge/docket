import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './index.css'

// import.meta.env.DEV is false in a build, so Vite drops this branch and Agentation never ships.
const DevFeedback = import.meta.env.DEV ? lazy(() => import('./dev-feedback')) : null

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
    {DevFeedback && <Suspense><DevFeedback /></Suspense>}
  </StrictMode>,
)
