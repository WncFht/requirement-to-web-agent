import React from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

function App() {
  return <main><h1>Application</h1><p>The project is ready for requirement implementation.</p></main>;
}

createRoot(document.getElementById('root')).render(<App />);
