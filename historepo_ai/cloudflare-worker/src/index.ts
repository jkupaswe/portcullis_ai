/**
 * Portcullis LLM Proxy - Cloudflare Worker
 *
 * This worker proxies LLM API requests to GROQ, bundling the API key
 * so pilot users don't need to configure credentials.
 *
 * Endpoints:
 * - POST /        : Proxy chat completion requests to GROQ
 * - GET  /health  : Health check endpoint for status monitoring
 * - OPTIONS /     : CORS preflight handler
 */

export interface Env {
  PILOT_CUSTOMER_API_KEY: string;
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    // Health check endpoint
    if (request.method === "GET" && url.pathname === "/health") {
      return new Response(
        JSON.stringify({
          status: "healthy",
          service: "portcullis-llm-proxy",
          timestamp: new Date().toISOString(),
          groq_configured: !!env.PILOT_CUSTOMER_API_KEY,
        }),
        {
          status: 200,
          headers: {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
          },
        }
      );
    }

    // Handle CORS preflight
    if (request.method === "OPTIONS") {
      return new Response(null, {
        headers: {
          "Access-Control-Allow-Origin": "*",
          "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
          "Access-Control-Allow-Headers": "Content-Type, X-Portcullis-Customer",
        },
      });
    }

    // Only allow POST requests for completions
    if (request.method !== "POST") {
      return new Response(
        JSON.stringify({ error: "Method not allowed. Use POST for completions or GET /health for status." }),
        {
          status: 405,
          headers: {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
          },
        }
      );
    }

    try {
      // Get customer identifier for logging (optional header from extension)
      const customerId = request.headers.get("X-Portcullis-Customer") || "unknown";

      // Parse the incoming request
      const body = await request.json();

      // Log the request (visible in Cloudflare dashboard)
      console.log(
        JSON.stringify({
          timestamp: new Date().toISOString(),
          customer: customerId,
          model: body.model || "unknown",
          messageCount: body.messages?.length || 0,
        })
      );

      // Forward to GROQ API
      const groqResponse = await fetch("https://api.groq.com/openai/v1/chat/completions", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.PILOT_CUSTOMER_API_KEY}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
      });

      // Get the response
      const responseData = await groqResponse.json();

      // Return with CORS headers
      return new Response(JSON.stringify(responseData), {
        status: groqResponse.status,
        headers: {
          "Content-Type": "application/json",
          "Access-Control-Allow-Origin": "*",
        },
      });
    } catch (error) {
      console.error("Proxy error:", error);
      return new Response(
        JSON.stringify({
          error: "Proxy error",
          message: error instanceof Error ? error.message : "Unknown error",
        }),
        {
          status: 500,
          headers: {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
          },
        }
      );
    }
  },
};
