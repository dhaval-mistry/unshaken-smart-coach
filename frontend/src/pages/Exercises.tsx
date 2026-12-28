import { useCallback } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { Icon } from '../components/icons'
import { ExerciseSearch } from '../templates/ExerciseSearch'
import { NewExercise } from '../templates/NewExercise'

export function Exercises() {
  const navigate = useNavigate()
  const { state } = useLocation() as { state: { search?: string } | null }
  // Kept beside the page, not in its address, so Back returns to the same search.
  const keep = useCallback((search: string) => { void navigate('/exercises', { replace: true, state: { search } }) }, [navigate])
  return (
    <section className="page library">
      <div className="heading">
        <h1>Exercises</h1>
        <Link to="/exercises/new" className="round" aria-label="New exercise"><Icon name="add" /></Link>
      </div>
      <ExerciseSearch start={state?.search} onSearch={keep} row={(exercise, words) => (
        <Link to={`/exercises/${exercise.id}`} className="row">{words}<span className="muted next"><Icon name="next" /></span></Link>
      )} />
    </section>
  )
}

export function MakeExercise() {
  const navigate = useNavigate()
  return (
    <div className="library">
      <NewExercise
        onCancel={() => navigate('/exercises')}
        onCreated={({ id }) => navigate(`/exercises/${id}`, { replace: true })}
      />
    </div>
  )
}
