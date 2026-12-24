// Only relay availability crosses this RPC. Chat contents and filesystem
// paths never come from the terminal client.
export const selection={
  id:"webagent-manual",
  methods:{select:{
    input:{type:"object",properties:{selected:{type:"boolean"}},required:["selected"],additionalProperties:false},
    output:{type:"object",properties:{ready:{type:"boolean"}},required:["ready"]}
  }},
  events:{}
};
