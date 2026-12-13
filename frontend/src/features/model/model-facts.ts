import { createContext } from 'react';
import type { ModelView } from '../../shared/api/resources/diagrams';
export const ModelFacts = createContext<ModelView | null>(null);
