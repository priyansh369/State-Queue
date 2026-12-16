export default function Table({ columns, data, rowKey, className = "" }) {
  return (
    <div className="table-wrap">
    <table className={`table ${className}`.trim()}>
      <thead>
        <tr>
          {columns.map((col) => (
            <th key={col.key}>{col.title}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {data.map((row) => (
          <tr
            key={row[rowKey] || row.id}
            data-priority={row.priority}
            data-status={row.status}
            data-escalation={row.escalation_required ? "true" : "false"}
          >
            {columns.map((col) => (
              <td key={col.key}>
                {col.render ? col.render(row[col.dataIndex], row) : row[col.dataIndex]}
              </td>
            ))}
          </tr>
        ))}
        {!data.length ? (
          <tr className="table-empty-row">
            <td colSpan={columns.length}>Nothing here yet.</td>
          </tr>
        ) : null}
      </tbody>
    </table>
    </div>
  );
}

