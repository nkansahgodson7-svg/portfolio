// Stickers on the face, clickable at the toolkit stop. `id` matches the `sticker-<id>` objects in me.glb
// (STICKERS in blender/build_me.py). Scene.tsx places them; ui/Stickers.tsx renders the buttons over them.
export const STICKERS = [
  { id: 'javascript', name: 'JavaScript', note: 'Used in the offline classroom quiz, with Node.js and Express.' },
  { id: 'react', name: 'React', note: 'Used in Gosyn, StudyLoop, the classroom quiz and Elene.' },
  { id: 'python', name: 'Python', note: 'The language I am strengthening now. Used in Glorious Grooming, with FastAPI.' },
  { id: 'typescript', name: 'TypeScript', note: 'Used in Gosyn, StudyLoop and the Personal AI CTO phone app.' },
  { id: 'rust', name: 'Rust', note: "Used in Gosyn's Windows app, with Tauri, and in the Personal AI CTO service." },
  { id: 'kotlin', name: 'Kotlin', note: 'Used in Skim, my Android news app, with Jetpack Compose.' },
  { id: 'gosyn', name: 'Gosyn', note: 'My school management platform for Ghanaian basic schools. This is the offline-first Windows app.' },
  { id: 'gosyn-teacher', name: 'Gosyn Teacher', note: 'The web app teachers use to take attendance in Gosyn.' },
  { id: 'gosyn-admin', name: 'Gosyn platform admin', note: 'The admin console for the whole Gosyn platform.' },
  { id: 'studyloop', name: 'StudyLoop', note: 'My AI study workspace: PDFs, slides and videos become chat answers, flashcards and quizzes.' },
  { id: 'skim', name: 'Skim', note: 'My Android app for AI and tech news.' },
  { id: 'quiz', name: 'Offline classroom quiz', note: 'A live quiz game that runs on local Wi-Fi, with no internet.' },
] as const

// Position on the timeline (0 = first résumé entry) where the stickers bounce and become clickable: the toolkit entry.
export const STICKER_STOP = 3
