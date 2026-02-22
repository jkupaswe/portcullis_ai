# Aim
The aim is to create the best possible review agent on the market. There are some key goals I'm keeping in mind and questions to answer:
- What does the competition currently do, and how will we be different? Competition in a market is good, but we must be able to answer, "How will we win?"
- How do we lay a concrete foundation in our approach that combats hallucination and sets us apart as a tool that has a high success/find rate and even higher signal/noise ratio?
- We don't want to be a wrapper, but how do we ensure that as AI inevitably improves over the coming years, our product improves as well, rather than seeming to be in competition against it? (i.e., how do we leverage the strengths of AI?)

# The Approach
## Foundational Tools
I'm convinced that the graph and temporal approach is sound. As such, the foundation will be built on:

### Tree-sitter
This is great for creating rich, highly contextual intra-file graphs
### SCIP
This complements Tree-sitter, filling out the graph for inter-file semantics and global (codebase-level) topologies
### Github API/library
Linchpin to get commits, files, PRs, comments, issues, and any other relevant codebase info we need
### A graph DB
I don't think we can keep the info just stored locally in gzip files. Not only do we end up paying a cost each time we need to unzip and load that data into memory, for decent-sized codebases, that would end up being a lot of memory, taxing the machine. Graph DBs already have efficient mechanisms for storing, loading, processing, and traversing data. Additionally, there are performance features like allowing us to run graph algoritms as procedures (more about that later). I haven't picked one yet, but there are hosted ones like Neo4j and Memgraph. There are also self-hosted ones. The question isn't if we should be using a graphDB, but which one.


## Initial pipeline workflow
The pipeline begins with a repository sync, cloning the codebase, and running the SCIP indexer for the primary languages. Concurrently, the system deploys Tree-sitter to parse the raw source code files. The resulting Abstract Syntax Tree is traversed to create property (ontology) graph nodes for every logical construct, with metadata including line numbers, byte ranges, file paths, and isolated documentation strings.

Once the baseline nodes are loaded into the graph database, the SCIP index is processed to draw the directed edges between them. Finally, to enable natural language querying and semantic search, the textual content of each node is embedded using a dense vector model (maybe.. I'm not 100% sure on this but it plays into how we'll leverage the strengths of LLMs). These high-dimensional embeddings are stored as graph node properties, facilitating a sophisticated hybrid search approach that seamlessly blends vector similarity with rigid graph traversal.

## Temporal Dynamics: How we capture codebase evolution (the motion picture)
TBD... needs some fleshing out

## Interpretation: Decoding Codebase architecture, change risk, etc
raw node and edge data must be algorithmically processed to create high-quality insights. To do this, we can leverage established graph theory algorithms and generate a mathematical context.

### Centrality Algorithms.
There are centrality algorithms, such as betweenness centrality, that we can use to determine the relative importance of nodes within a graph. It would help in determining load-bearing components and blast radius of changes. Changes to a highly connected node should be given more scrutiny. 
Degree Centrality measures the volume of incoming and outgoing dependencies connected to a node. A class or utility module exhibiting an exceptionally high in-degree serves as a core dependency for numerous other systems. 
I actually worked on one of these algorithms for my high-performance computing class and [open-sourced it](https://github.com/zenhorace/Betweenness_Centrality). 

### Community Detection Algorithms for Architectural Drift
Most software systems employ a modular design, with bounded contexts. Community detection algorithms group nodes based on their structural proximity and relationship density, effectively mapping the system's implicit, real-world architecture (as opposed to the theoretical architecture documented in external wikis).

The Louvain Modularity algorithm iteratively optimizes the density of edges within communities while minimizing the edges between them. This mathematical model perfectly mirrors SWE principles of high cohesion and low coupling. Similarly, the Label Propagation algorithm assigns nodes to communities based on the affiliations of their immediate neighbors, identifying tight behavioral clusters.

### Path-finding and cycle detection
I'm not convinced we need cycle detection with modern-day languages, but we can keep them in mind, and there are a plethora.
Path-finding ones are more useful as part of a framework, eg security contexts. Like, they can help trace dataflow. Eg how data goes from an HTTP endpoint to a B write. We could direct higher security scrutiny to that path, make sure no unsanitized inputs, or bypassing auth middleware.


## Convert data to insights with LLM help (how we improve with LLMs)
### Neuro-symbolic code review
This aims to integrate the fluid, semantic pattern-recognition strengths of LLMs with the absolute, deterministic logic of symbolic systems (the ontology/knowledge graph).  
Here, in addition to the algorithms we run by default, we can allow engineering teams to specify system policies written in natural language (e.g., "Frontend components must never directly invoke internal microservice APIs."). The LLM acts as a translation layer, converting this plain-English intent into a deterministic graph query.

When a pull request is submitted, the modified code is parsed and instantiated as a temporary subgraph. The pre-defined deterministic queries are executed against this structure. If a query returns a positive match, a definitive policy violation exists. The LLM is subsequently fed the violation data, the surrounding context from the graph, and relevant historical commits. The model then formulates a highly specific, human-readable explanation, pinpointing the exact location of the violation, explaining the architectural rationale behind the rule, and suggesting a compliant alternative. Because the actual rule enforcement relies on a deterministic mathematical query rather than probabilistic text generation, AI hallucinations are virtually eliminated, and the signal-to-noise ratio is drastically improved.

### GraphRAG with advanced context
GraphRAG utilizes the defined edges of the knowledge graph to systematically assemble context. If a pull request alters `Function Alpha`, the GraphRAG pipeline executes a multidirectional traversal radiating outward from that specific node. It retrieves the full AST body of `Function Alpha`; it traverses the CALLS edges backwards to retrieve all upstream controllers that invoke it; and it traverses the IMPORTS edges forwards to retrieve the type definitions and external interfaces it relies upon. This structurally aware context assembly ensures the LLM receives a complete, unbroken snapshot of the execution flow. 

Then we can have a targeted prompt like "You are reviewing a modification to Function Alpha. The developer has altered the return type from a string to an object. Attached are the implementations of Function Alpha and the three upstream controllers that depend on it. Analyze if this return type modification will induce runtime failures or unhandled exceptions in the upstream controllers". This precise context keeps LLMs focused and on-track to discover issues.

### Vulnerability detection
There are some open-source/academic papers around using code graphs for this. I've seen the "LLMxCPG framework"

### Filtering false positives.
To be fleshed out. But it uses historical context (former comments) and SWE's active interactions with the tool to learn what the team implicitly cares more or less about.
