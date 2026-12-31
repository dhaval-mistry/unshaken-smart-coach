import { Link, NavLink, Outlet, useLocation } from 'react-router'
import { Icon, Logo } from './icons'

/** Menu at the bottom on a phone, at the top on a wide screen. */
export function Layout({ name }: { name: string }) {
  const inWorkouts = /^\/(templates|workout)(\/|$)/.test(useLocation().pathname)
  return (
    <div className="app">
      <header className="top">
        <Link to="/" className="home-link"><Logo /></Link>
        <nav aria-label="Main" className="menu">
          <NavLink to="/" end className={({ isActive }) => (isActive || inWorkouts ? 'active' : '')}><Icon name="workouts" />Workouts</NavLink>
          <NavLink to="/exercises"><Icon name="exercises" />Exercises</NavLink>
          <NavLink to="/progress"><Icon name="progress" />Progress</NavLink>
          <NavLink to="/history"><Icon name="history" />History</NavLink>
        </nav>
        <Link to="/profile" className="avatar" aria-label="Your profile">
          {Array.from(name)[0]?.toUpperCase()}
        </Link>
      </header>
      <main><Outlet /></main>
    </div>
  )
}
