const PageHeader = ({ icon: Icon, title, sub, children }) => (
  <div className="page-head page-enter">
    <div className="titles">
      {Icon && (
        <div className="glyph frame">
          <span className="frame-b" />
          <Icon size={26} strokeWidth={1.6} />
        </div>
      )}
      <div>
        <h1>{title}</h1>
        {sub && <p className="sub">{sub}</p>}
      </div>
    </div>
    {children && <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>{children}</div>}
  </div>
);

export default PageHeader;
