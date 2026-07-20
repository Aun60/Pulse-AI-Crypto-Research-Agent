# """
# Robust agent loop for Pulse AI.

# Key fixes:
# - GROQ_MODEL can be changed from .env without editing code.
# - API/provider failures no longer crash FastAPI with an unhandled 500.
# - Tool calls are serialized back into plain dictionaries.
# - Duplicate tool calls are cached to avoid wasting the iteration budget.
# - After tool calls, the model is explicitly told to synthesize an answer.
# - If the normal loop reaches its cap, a final no-tools synthesis call is made.
# """

# import json
# import os

# from dotenv import load_dotenv
# from groq import Groq

# from agent.tools import TOOL_FUNCTIONS, TOOL_SCHEMAS

# load_dotenv()

# GROQ_KEY = os.getenv("GROQ_API_KEY")
# MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
# MAX_ITERATIONS = 6

# SYSTEM_PROMPT = """
# You are Pulse AI, a crypto research assistant embedded in a live market dashboard.

# Available tools:
# - search_knowledge_base: grounded explanations of crypto concepts
# - get_live_price: current price and 24h change
# - calculate_volatility: recent realized volatility
# - get_trending_coins: currently trending coins

# Rules:
# 1. For conceptual questions such as "what is volatility", use the knowledge-base tool once, then answer.
# 2. For comparisons, call only the tools needed for each named coin, then compare the returned values.
# 3. Never repeatedly call the same tool with the same arguments.
# 4. Tool results are evidence. Once sufficient evidence is available, stop calling tools and answer.
# 5. Do not claim that a coin is guaranteed to be profitable or tell the user what they must buy.
#    For "what should I buy" questions, compare available market evidence and explain uncertainty.
# 6. Keep the final answer concise and directly answer the question.
# """.strip()


# def _assistant_message_dict(message) -> dict:
#     """Convert Groq's SDK message object into API-compatible plain dictionaries."""
#     result = {
#         "role": "assistant",
#         "content": message.content or "",
#     }
#     if message.tool_calls:
#         result["tool_calls"] = [
#             {
#                 "id": tc.id,
#                 "type": "function",
#                 "function": {
#                     "name": tc.function.name,
#                     "arguments": tc.function.arguments,
#                 },
#             }
#             for tc in message.tool_calls
#         ]
#     return result


# def _final_synthesis(client: Groq, messages: list, trace: list) -> dict:
#     """Force a final answer without exposing tools again."""
#     synthesis_messages = messages + [{
#         "role": "system",
#         "content": (
#             "You have finished gathering evidence. Do not request any more tools. "
#             "Using the tool results already present in the conversation, give the "
#             "best concise final answer now. If evidence is insufficient, say exactly "
#             "what is missing instead of looping."
#         ),
#     }]
#     response = client.chat.completions.create(
#         model=MODEL,
#         messages=synthesis_messages,
#     )
#     answer = response.choices[0].message.content or "I could not produce a final answer."
#     trace.append({"type": "final_synthesis"})
#     return {"answer": answer, "trace": trace}


# def run_agent(user_question: str) -> dict:
#     if not GROQ_KEY:
#         raise RuntimeError(
#             "GROQ_API_KEY is missing. Add it to .env locally or to your deployment environment variables."
#         )

#     client = Groq(api_key=GROQ_KEY)
#     messages = [
#         {"role": "system", "content": SYSTEM_PROMPT},
#         {"role": "user", "content": user_question},
#     ]
#     trace = []
#     tool_cache = {}

#     for iteration in range(MAX_ITERATIONS):
#         response = client.chat.completions.create(
#             model=MODEL,
#             messages=messages,
#             tools=TOOL_SCHEMAS,
#             tool_choice="auto",
#         )
#         choice = response.choices[0].message

#         if not choice.tool_calls:
#             return {
#                 "answer": choice.content or "I could not produce an answer.",
#                 "trace": trace + [{"type": "final_answer", "iteration": iteration}],
#             }

#         messages.append(_assistant_message_dict(choice))

#         for tool_call in choice.tool_calls:
#             tool_name = tool_call.function.name

#             try:
#                 tool_args = json.loads(tool_call.function.arguments or "{}")
#             except json.JSONDecodeError:
#                 tool_args = {}

#             cache_key = (
#                 tool_name,
#                 json.dumps(tool_args, sort_keys=True, separators=(",", ":")),
#             )

#             if cache_key in tool_cache:
#                 result_text = tool_cache[cache_key]
#                 cached = True
#             else:
#                 cached = False
#                 tool_fn = TOOL_FUNCTIONS.get(tool_name)

#                 if tool_fn is None:
#                     result_text = f"Error: unknown tool '{tool_name}'"
#                 else:
#                     try:
#                         result_text = str(tool_fn(**tool_args))
#                     except Exception as exc:
#                         result_text = f"Error running {tool_name}: {type(exc).__name__}: {exc}"

#                 tool_cache[cache_key] = result_text

#             trace.append({
#                 "type": "tool_call",
#                 "iteration": iteration,
#                 "tool": tool_name,
#                 "arguments": tool_args,
#                 "result": result_text,
#                 "cached": cached,
#             })

#             messages.append({
#                 "role": "tool",
#                 "tool_call_id": tool_call.id,
#                 "content": result_text,
#             })

#         # This nudge prevents models from needlessly repeating a tool after
#         # receiving enough evidence.
#         messages.append({
#             "role": "system",
#             "content": (
#                 "Review the tool results you just received. If they are sufficient, "
#                 "answer the user's original question now. Do not repeat an identical tool call."
#             ),
#         })

#     # The old code returned a generic "tool-call budget" failure here.
#     # Instead, make one final model call with tools disabled.
#     return _final_synthesis(client, messages, trace)


"""
agent_loop.py
=============
This version keeps the good defensive additions (message serialization,
duplicate-call caching, forced final synthesis after max iterations) but
adds the ONE fix that actually addresses the errors in your screenshot:
retrying when Groq itself rejects a request with 'tool_use_failed'.

WHY THAT ERROR HAPPENS (READ THIS)
--------------------------------------
Llama 3.3 70B occasionally generates a malformed function-call -- instead
of clean structured JSON, it leaks raw text like
'<function=search_knowledge_base{"query": "volatility"}</function>'
into its response. Groq's API validates the model's output BEFORE
returning it to you, and if the tool call doesn't parse cleanly, it
rejects the ENTIRE request with a 400 error, code 'tool_use_failed'.

This happens on the very FIRST client.chat.completions.create() call in
run_agent() -- before your loop, your caching, or anything else in this
file has a chance to run. That's why none of the loop-level robustness
fixes (caching, nudging, forced synthesis) touched the bug: the request
never got far enough to reach them.

It's also somewhat random -- the same question re-sent often succeeds,
because sampling temperature means the model doesn't generate the exact
same output twice. That's what makes RETRYING the failing call the
correct fix, rather than trying to prevent it entirely (you can reduce
frequency with prompt tweaks, but you can't eliminate it -- so handle it
gracefully instead).
"""

import json
import os
import time

from dotenv import load_dotenv
from groq import Groq, BadRequestError

from agent.tools import TOOL_FUNCTIONS, TOOL_SCHEMAS

load_dotenv()

GROQ_KEY = os.getenv("GROQ_API_KEY")
MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
MAX_ITERATIONS = 6
MAX_RETRIES_PER_CALL = 2  # how many times to retry a single failed API call

SYSTEM_PROMPT = """
You are Pulse AI, a crypto research assistant embedded in a live market dashboard.

Available tools:
- search_knowledge_base: grounded explanations of crypto concepts
- get_live_price: current price and 24h change
- calculate_volatility: recent realized volatility
- get_trending_coins: currently trending coins

Rules:
1. For conceptual questions such as "what is volatility", use the knowledge-base tool once, then answer.
2. For comparisons, call only the tools needed for each named coin, then compare the returned values.
3. Never repeatedly call the same tool with the same arguments.
4. Tool results are evidence. Once sufficient evidence is available, stop calling tools and answer.
5. Do not claim that a coin is guaranteed to be profitable or tell the user what they must buy.
   For "what should I buy" questions, compare available market evidence and explain uncertainty.
6. Keep the final answer concise and directly answer the question.
""".strip()


def _assistant_message_dict(message) -> dict:
    """Convert Groq's SDK message object into an API-compatible plain dict."""
    result = {
        "role": "assistant",
        "content": message.content or "",
    }
    if message.tool_calls:
        result["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                },
            }
            for tc in message.tool_calls
        ]
    return result


def _call_model_with_retry(client: Groq, messages: list, use_tools: bool, trace: list):
    """
    THE ACTUAL FIX. Wraps a single chat.completions.create() call with
    retry logic specifically for the 'tool_use_failed' error.

    Why retry instead of catching-and-giving-up: this error is caused by
    the model's own output being malformed on that specific sampling
    pass -- it is not caused by anything wrong in our request. Calling
    again with the IDENTICAL input often succeeds, because the model's
    next generation is not guaranteed to be malformed the same way.

    Why only retry THIS error and not others: a real auth failure, rate
    limit, or network error retrying blindly could hammer the API or
    hide a genuine bug. We only special-case the one error we know is
    transient and model-generation-related.
    """
    last_error = None
    for attempt in range(MAX_RETRIES_PER_CALL + 1):
        try:
            kwargs = {"model": MODEL, "messages": messages}
            if use_tools:
                kwargs["tools"] = TOOL_SCHEMAS
                kwargs["tool_choice"] = "auto"
            return client.chat.completions.create(**kwargs)

        except BadRequestError as e:
            body = getattr(e, "body", None) or {}
            error_code = (body.get("error") or {}).get("code")
            last_error = e

            if error_code == "tool_use_failed" and attempt < MAX_RETRIES_PER_CALL:
                trace.append({
                    "type": "retry",
                    "reason": "tool_use_failed",
                    "attempt": attempt + 1,
                })
                time.sleep(0.5)  # brief pause before retrying
                continue

            # Either a different error, or we've used up our retries --
            # give up and let the caller handle it.
            raise last_error

    raise last_error


def _final_synthesis(client: Groq, messages: list, trace: list) -> dict:
    """Force a final answer without exposing tools again."""
    synthesis_messages = messages + [{
        "role": "system",
        "content": (
            "You have finished gathering evidence. Do not request any more tools. "
            "Using the tool results already present in the conversation, give the "
            "best concise final answer now. If evidence is insufficient, say exactly "
            "what is missing instead of looping."
        ),
    }]
    response = _call_model_with_retry(client, synthesis_messages, use_tools=False, trace=trace)
    answer = response.choices[0].message.content or "I could not produce a final answer."
    trace.append({"type": "final_synthesis"})
    return {"answer": answer, "trace": trace}


def run_agent(user_question: str) -> dict:
    if not GROQ_KEY:
        raise RuntimeError(
            "GROQ_API_KEY is missing. Add it to .env locally or to your deployment environment variables."
        )

    client = Groq(api_key=GROQ_KEY)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_question},
    ]
    trace = []
    tool_cache = {}

    for iteration in range(MAX_ITERATIONS):
        try:
            response = _call_model_with_retry(client, messages, use_tools=True, trace=trace)
        except BadRequestError:
            # Retries exhausted. Rather than crash the whole request,
            # fall back to a plain answer with tools disabled -- this
            # keeps the user experience graceful even when the model's
            # tool-calling is having a bad moment.
            trace.append({"type": "tool_calling_unavailable_fallback"})
            return _final_synthesis(client, messages, trace)

        choice = response.choices[0].message

        if not choice.tool_calls:
            return {
                "answer": choice.content or "I could not produce an answer.",
                "trace": trace + [{"type": "final_answer", "iteration": iteration}],
            }

        messages.append(_assistant_message_dict(choice))

        for tool_call in choice.tool_calls:
            tool_name = tool_call.function.name

            try:
                tool_args = json.loads(tool_call.function.arguments or "{}")
            except json.JSONDecodeError:
                tool_args = {}

            cache_key = (
                tool_name,
                json.dumps(tool_args, sort_keys=True, separators=(",", ":")),
            )

            if cache_key in tool_cache:
                result_text = tool_cache[cache_key]
                cached = True
            else:
                cached = False
                tool_fn = TOOL_FUNCTIONS.get(tool_name)

                if tool_fn is None:
                    result_text = f"Error: unknown tool '{tool_name}'"
                else:
                    try:
                        result_text = str(tool_fn(**tool_args))
                    except Exception as exc:
                        result_text = f"Error running {tool_name}: {type(exc).__name__}: {exc}"

                tool_cache[cache_key] = result_text

            trace.append({
                "type": "tool_call",
                "iteration": iteration,
                "tool": tool_name,
                "arguments": tool_args,
                "result": result_text,
                "cached": cached,
            })

            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": result_text,
            })

        # This nudge prevents models from needlessly repeating a tool after
        # receiving enough evidence.
        messages.append({
            "role": "system",
            "content": (
                "Review the tool results you just received. If they are sufficient, "
                "answer the user's original question now. Do not repeat an identical tool call."
            ),
        })

    # Max iterations reached without a final answer -- force one.
    return _final_synthesis(client, messages, trace)