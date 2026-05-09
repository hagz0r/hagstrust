import {
  Activity,
  BarChart3,
  Database,
  FileCheck2,
  GitCompare,
  Layers3,
  Search,
  ShieldAlert,
} from "lucide-react";

type Candidate = {
  source: string;
  candidate: string;
  sourceRank: string;
  candidateRank: string;
  game: string;
  similarity: number;
  confidence: number;
  status: "review" | "high" | "low";
  evidence: string[];
};

type Batch = {
  id: string;
  partner: string;
  game: string;
  artifacts: number;
  players: number;
  status: "processing" | "completed" | "failed";
  received: string;
};

const batches: Batch[] = [
  {
    id: "faceit-week-2026-18",
    partner: "FACEIT",
    game: "CS2",
    artifacts: 18420,
    players: 91306,
    status: "processing",
    received: "2026-05-09 08:10",
  },
  {
    id: "riot-placement-lab",
    partner: "Riot",
    game: "Valorant",
    artifacts: 2200,
    players: 7410,
    status: "completed",
    received: "2026-05-08 22:40",
  },
  {
    id: "cs2-backfill-2026-17",
    partner: "FACEIT",
    game: "CS2",
    artifacts: 38112,
    players: 141220,
    status: "completed",
    received: "2026-05-07 03:00",
  },
];

const candidates: Candidate[] = [
  {
    source: "faceit:cs2:player2",
    candidate: "faceit:cs2:player1",
    sourceRank: "FACEIT 3",
    candidateRank: "FACEIT 10",
    game: "CS2",
    similarity: 0.9,
    confidence: 0.78,
    status: "high",
    evidence: [
      "Aim stability within top 3% distance",
      "Weapon profile highly similar",
      "Stop-shoot timing highly similar",
    ],
  },
  {
    source: "riot:valorant:new_account_481",
    candidate: "faceit:cs2:player1",
    sourceRank: "Unplaced",
    candidateRank: "FACEIT 10",
    game: "Cross-game",
    similarity: 0.83,
    confidence: 0.62,
    status: "review",
    evidence: [
      "Universal mechanics vector is close",
      "Reaction tempo is above new-player baseline",
      "Raw mechanics exceed target entry bucket",
    ],
  },
  {
    source: "faceit:cs2:player77",
    candidate: "faceit:cs2:player18",
    sourceRank: "FACEIT 5",
    candidateRank: "FACEIT 6",
    game: "CS2",
    similarity: 0.71,
    confidence: 0.42,
    status: "low",
    evidence: ["Similarity is mostly driven by weapon distribution"],
  },
];

const metrics = [
  { label: "Artifacts processed", value: "58.7k", tone: "blue" },
  { label: "Players fingerprinted", value: "239.9k", tone: "green" },
  { label: "High-confidence links", value: "418", tone: "amber" },
  { label: "Feedback precision", value: "86.4%", tone: "violet" },
];

export function App() {
  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand">
          <ShieldAlert size={24} />
          <div>
            <strong>Hagstrust</strong>
            <span>Enterprise Console</span>
          </div>
        </div>
        <nav className="nav">
          <a className="active" href="#overview">
            <Activity size={18} />
            Overview
          </a>
          <a href="#batches">
            <FileCheck2 size={18} />
            Batches
          </a>
          <a href="#candidates">
            <GitCompare size={18} />
            Candidates
          </a>
          <a href="#rank">
            <BarChart3 size={18} />
            Rank Placement
          </a>
          <a href="#adapters">
            <Layers3 size={18} />
            Adapters
          </a>
        </nav>
      </aside>

      <section className="content">
        <header className="topbar">
          <div>
            <h1>Global Player Intelligence</h1>
            <p>Batch ingest, fingerprints, linked accounts, and review evidence.</p>
          </div>
          <label className="search">
            <Search size={18} />
            <input placeholder="Search account, batch, or partner" />
          </label>
        </header>

        <section className="metric-grid" id="overview">
          {metrics.map((metric) => (
            <article className={`metric metric-${metric.tone}`} key={metric.label}>
              <span>{metric.label}</span>
              <strong>{metric.value}</strong>
            </article>
          ))}
        </section>

        <section className="split">
          <section className="panel" id="batches">
            <div className="panel-head">
              <div>
                <h2>Batch Processing</h2>
                <p>Partner uploads and workflow state.</p>
              </div>
              <Database size={20} />
            </div>
            <table>
              <thead>
                <tr>
                  <th>Batch</th>
                  <th>Partner</th>
                  <th>Game</th>
                  <th>Artifacts</th>
                  <th>Players</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {batches.map((batch) => (
                  <tr key={batch.id}>
                    <td>
                      <strong>{batch.id}</strong>
                      <span>{batch.received}</span>
                    </td>
                    <td>{batch.partner}</td>
                    <td>{batch.game}</td>
                    <td>{batch.artifacts.toLocaleString()}</td>
                    <td>{batch.players.toLocaleString()}</td>
                    <td>
                      <span className={`status ${batch.status}`}>{batch.status}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section className="panel compact" id="rank">
            <div className="panel-head">
              <div>
                <h2>Rank Placement</h2>
                <p>Cross-game placement signal.</p>
              </div>
              <BarChart3 size={20} />
            </div>
            <div className="rank-box">
              <span>Valorant target bucket</span>
              <strong>Ascendant candidate</strong>
              <div className="bar">
                <span style={{ width: "72%" }} />
              </div>
              <p>Confidence 0.72 from universal FPS traits and opted-in network data.</p>
            </div>
          </section>
        </section>

        <section className="panel" id="candidates">
          <div className="panel-head">
            <div>
              <h2>Linked Account Candidates</h2>
              <p>Review-ready similarity results with evidence.</p>
            </div>
            <GitCompare size={20} />
          </div>
          <div className="candidate-list">
            {candidates.map((candidate) => (
              <article className="candidate" key={`${candidate.source}-${candidate.candidate}`}>
                <div className="candidate-main">
                  <div>
                    <span className="eyebrow">{candidate.game}</span>
                    <h3>{candidate.source}</h3>
                    <p>
                      compared with <strong>{candidate.candidate}</strong>
                    </p>
                  </div>
                  <div className="score-row">
                    <Score label="Similarity" value={candidate.similarity} />
                    <Score label="Confidence" value={candidate.confidence} />
                    <span className={`status ${candidate.status}`}>{candidate.status}</span>
                  </div>
                </div>
                <div className="rank-row">
                  <span>{candidate.sourceRank}</span>
                  <span>{candidate.candidateRank}</span>
                </div>
                <ul className="evidence">
                  {candidate.evidence.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </article>
            ))}
          </div>
        </section>
      </section>
    </main>
  );
}

function Score({ label, value }: { label: string; value: number }) {
  return (
    <div className="score">
      <span>{label}</span>
      <strong>{Math.round(value * 100)}%</strong>
    </div>
  );
}
