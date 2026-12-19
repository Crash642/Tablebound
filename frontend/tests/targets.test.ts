import { describe, expect, it } from 'vitest';
import { targetFor } from '../src/game/panels';

// Task §11 (UI walkthrough of the shipped campaigns): a field medic could not heal a companion from the panel — an ally
// ability took its target only from a selected ENEMY (so it went to the healer, or to the enemy and was refused).
describe('the target of an ability or item comes from the selected cell by its kind', () => {
  it('an ally action goes to the hero on the selected cell, never to a selected enemy', () => {
    expect(targetFor('ally', null, 'h2', null)).toEqual({ target: 'h2' });
    expect(targetFor('ally', 'wolf', null, null)).toEqual({});              // the server applies it to the user
    expect(targetFor('ally', 'wolf', null, 'h1')).toEqual({ target: 'h1' }); // items name the user explicitly
  });
  it('an enemy action needs a selected enemy', () => {
    expect(targetFor('enemy', 'wolf', 'h2', 'h1')).toEqual({ target: 'wolf' });
    expect(targetFor('enemy', null, 'h2', 'h1')).toEqual({});
  });
  it('self and party actions carry no target', () => {
    expect(targetFor('self', 'wolf', 'h2', 'h1')).toEqual({});
    expect(targetFor('party', 'wolf', 'h2', 'h1')).toEqual({});
  });
});
