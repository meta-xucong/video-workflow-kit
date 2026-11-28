import React from 'react';
import {Img} from 'remotion';

// For native canvas coordinates: choose a width minus gap that divides by two.
export function PairedCards({left, top, width, height, gap = 24, radius = 36, cards}) {
  if (!Array.isArray(cards) || cards.length !== 2) throw new Error('PairedCards needs two items');
  if (![left, top, width, height, gap, radius].every(Number.isInteger) ||
      left < 0 || top < 0 || gap < 0 || radius < 0 || height < 4 ||
      width - gap < 8 || (width - gap) % 2 !== 0) {
    throw new Error('Use integer geometry and equal whole-pixel columns');
  }
  return <div style={{
    position: 'absolute', left, top, width, display: 'grid', gap,
    gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
  }}>
    {cards.map(({id, src, children}) => <div key={id} style={{
      position: 'relative', width: '100%', height, minWidth: 0, overflow: 'hidden',
      boxSizing: 'border-box', border: '2px solid #aabfdd', borderRadius: radius,
      background: '#182238', color: 'white',
    }}>
      {src && <Img src={src} style={{width: '100%', height: '100%', objectFit: 'cover'}} />}
      {children}
    </div>)}
  </div>;
}
