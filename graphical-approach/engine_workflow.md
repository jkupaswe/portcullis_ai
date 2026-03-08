# The initial, minimal engine worflow.

**Note: When you spin up the Memgraph Docker, pass these specific flags to memgraph:**

- --storage-wal-enabled=false: This turns off the Write-Ahead Log. Because you don't care about crash recovery in the middle of a CI job, turning this off eliminates disk I/O bottlenecks and speeds up graph updates.

- --storage-snapshot-interval-sec=0: This disables automatic, time-based snapshots.

- --storage-snapshot-retention-count=1: This guarantees that when you do manually trigger a snapshot, Memgraph automatically deletes the older ones, keeping your disk footprint tiny.

- --storage-mode=IN_MEMORY_TRANSACTIONAL: Keeps the database fully ACID compliant so you can enforce uniqueness constraints on your AST nodes.

Also mount a volume on the docker container:
- -v /tmp/memgraph_export:/var/lib/memgraph

## The Initial Baseline (Generating the Graph)
For a new repository, you need to generate the "at rest" baseline.

1. Parse Source Code: Run Tree-sitter and SCIP against the main branch of the repo.

1. Start Memgraph: Spin up a temporary Memgraph Docker container with the flags above.

1. Ingest Data: Push the parsed AST into Memgraph using Python (gqlalchemy or the Neo4j driver).

1. Create the Snapshot: Run the Cypher query CREATE SNAPSHOT;. This dumps the entire RAM state into a single .snapshot file inside /var/lib/memgraph/snapshots/.

1. The engine should run all the necessary and helpful analysis on the graph db, using the MAGE library or built-in functions, to determine things like betweenness centrality, architectural drift etc. 

1. Write out results to a markdown file. Include analysis and recommendations.

1. Destroy: Kill the Docker container. The graph is now "at rest."