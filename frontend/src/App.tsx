import DashboardPage from './pages/DashboardPage'
import HistoryPage from './pages/HistoryPage'
import { useRoute } from './lib/route'

// Two pages, chosen by the URL hash: the platform dashboard and the signal history page.
export default function App() {
  return useRoute() === 'history' ? <HistoryPage /> : <DashboardPage />
}
