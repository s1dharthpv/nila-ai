"""Starting points for the "Add a model" dialog: where each common provider's API lives, so an administrator only has to
supply a model name and a key. The model name is never preset, because providers retire and rename models; see the
provider's own list. Base URLs come from each provider's documentation. A preset is only a prefill: the result is an
ordinary Nila Provider record that can be edited, and it starts switched off."""

PRESETS = {
	"Groq": {
		"adapter": "openai_compatible",
		"base_url": "https://api.groq.com/openai/v1",
		"locality": "Cloud",
		"needs_key": True,
		"example_model": "openai/gpt-oss-20b",
		"note": "Hosted. Has a free tier with rate limits; check Groq's terms for how free-tier data is used.",
	},
	"Google Gemini": {
		"adapter": "openai_compatible",
		"base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
		"locality": "Cloud",
		"needs_key": True,
		"example_model": "gemini-flash-latest",
		"note": "Hosted. Free keys are rate limited; check Google's terms for how free-tier data is used.",
	},
	"OpenAI": {
		"adapter": "openai_compatible",
		"base_url": "https://api.openai.com/v1",
		"locality": "Cloud",
		"needs_key": True,
		"example_model": "",
		"note": "Hosted, paid. Use a model name from OpenAI's current model list.",
	},
	"Anthropic (Claude)": {
		"adapter": "anthropic",
		"base_url": "https://api.anthropic.com",
		"locality": "Cloud",
		"needs_key": True,
		"example_model": "",
		"note": "Hosted, paid. Use a model name from Anthropic's current model list.",
	},
	"Ollama Cloud": {
		"adapter": "openai_compatible",
		"base_url": "https://ollama.com/v1",
		"locality": "Cloud",
		"needs_key": True,
		"example_model": "",
		"note": "Hosted by Ollama. Needs an Ollama API key and credits.",
	},
	"Ollama on your own network": {
		"adapter": "openai_compatible",
		"base_url": "http://localhost:11434/v1",
		"locality": "Local",
		"needs_key": False,
		"example_model": "gemma3:4b",
		"note": "Runs on your own machine or network; nothing leaves it. Small models on a CPU are slow. Change the address if Ollama is on another machine.",
	},
	"Other (OpenAI-compatible)": {
		"adapter": "openai_compatible",
		"base_url": "",
		"locality": "Cloud",
		"needs_key": True,
		"example_model": "",
		"note": "Any server that offers an OpenAI-style chat completions endpoint. Enter its base URL.",
	},
}
