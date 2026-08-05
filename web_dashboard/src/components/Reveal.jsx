import { useEffect, useRef, useState } from 'react';

/* Scroll-triggered reveal wrapper. Direction: 'up' (default) | 'left' | 'right' | 'zoom' */
const Reveal = ({ children, dir = 'up', delay = 0, className = '', as: Tag = 'div', ...rest }) => {
  const ref = useRef(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setVisible(true);
          io.disconnect();
        }
      },
      { threshold: 0.12, rootMargin: '0px 0px -40px 0px' }
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);

  const dirClass = dir === 'left' ? 'from-left' : dir === 'right' ? 'from-right' : dir === 'zoom' ? 'zoom' : '';

  return (
    <Tag
      ref={ref}
      className={`reveal ${dirClass} ${visible ? 'visible' : ''} ${className}`}
      style={delay ? { transitionDelay: `${delay}ms` } : undefined}
      {...rest}
    >
      {children}
    </Tag>
  );
};

export default Reveal;
