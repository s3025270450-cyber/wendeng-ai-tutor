<script setup lang="ts">
defineProps<{ theme: string }>()
</script>
<template>
  <svg viewBox="0 0 286 184" fill="none" class="art" aria-hidden="true">
    <defs>
      <radialGradient id="core" cx=".3" cy=".24" r=".8">
        <stop stop-color="#61998e" />
        <stop offset=".52" stop-color="#297265" />
        <stop offset="1" stop-color="#0b443d" />
      </radialGradient>
      <radialGradient id="shell" cx=".25" cy=".22" r=".83">
        <stop stop-color="#fff" />
        <stop offset=".5" stop-color="#fffef2" />
        <stop offset="1" stop-color="#a5c7ba" />
      </radialGradient>
      <linearGradient id="link">
        <stop stop-color="#80a49e" />
        <stop offset="1" stop-color="#cee5d6" />
      </linearGradient>
    </defs>
    <g stroke="#60998b" opacity=".5" stroke-dasharray="3 5">
      <ellipse cx="152" cy="92" rx="120" ry="54" transform="rotate(-22 152 92)" />
      <circle cx="152" cy="90" r="76" />
    </g>
    <g fill="#e8ae42">
      <path
        d="M60 22q0 12 12 12-12 0-12 12 0-12-12-12 12 0 12-12M247 120q0 9 9 9-9 0-9 9 0-9-9-9 9 0 9-9"
      />
      <circle cx="85" cy="155" r="3" />
    </g>
    <g v-if="theme === 'chem'">
      <path
        d="M150 27 74 128 215 112 150 27 144 156 74 128M144 156 215 112"
        stroke="#559b88"
        stroke-dasharray="3 4"
      />
      <path
        d="M150 27 148 90 215 112M74 128 148 90 144 156"
        stroke="url(#link)"
        stroke-width="10"
        stroke-linejoin="round"
      />
      <g fill="url(#shell)">
        <circle cx="150" cy="27" r="17" />
        <circle cx="74" cy="128" r="19" />
        <circle cx="215" cy="112" r="17" />
        <circle cx="144" cy="156" r="21" />
      </g>
      <circle cx="148" cy="90" r="34" fill="url(#core)" />
      <g fill="#4d7769" font-size="13" text-anchor="middle" font-family="Georgia" font-style="italic">
        <text x="150" y="32">H</text>
        <text x="74" y="133">H</text>
        <text x="215" y="117">H</text>
        <text x="144" y="161">H</text>
        <text x="148" y="98" font-size="24" fill="#f2fff6">C</text>
        <text x="221" y="49" font-size="17">CH₄</text>
      </g>
    </g>
    <g v-else-if="theme === 'math'" stroke="#226c5f" stroke-width="2">
      <path d="M40 130H255M146 18V165" opacity=".4" />
      <path d="M60 35Q145 251 231 35" stroke-width="4" />
      <path d="M134 162 233 34" stroke="#e09d35" stroke-width="3" />
      <circle cx="188" cy="89" r="6" fill="#fff" />
    </g>
    <g v-else-if="theme === 'physics'">
      <circle cx="111" cy="96" r="33" fill="url(#core)" />
      <circle cx="185" cy="96" r="33" fill="url(#shell)" />
      <path d="M52 45H114L104 35M230 143H175L185 153" stroke="#447f6b" stroke-width="4" />
    </g>
    <g v-else transform="translate(76 42)">
      <path
        d="M0 10Q38 -6 72 15Q110 -6 144 10V98Q103 84 72 104Q39 84 0 98Z"
        fill="url(#shell)"
        stroke="#216a58"
        stroke-width="3"
      />
      <path
        d="M72 15V102M13 36L54 39M13 55L54 58M91 37L132 33M91 57L132 53"
        stroke="#438573"
        stroke-width="3"
      />
    </g>
  </svg>
</template>
