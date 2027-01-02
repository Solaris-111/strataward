import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.tsx'
import './index.css'
import './components/interactions.css'
import './components/feedback.css'
import './components/workspace.css'
import './components/routeReview.css'
import './components/sourceReader.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
