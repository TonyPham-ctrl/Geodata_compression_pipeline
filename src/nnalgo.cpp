#include <vector>
#include <string>
#include <iostream>
#include <bits/stdc++.h>
#include <unordered_map>
using namespace std;
struct block{
    int x,y,z;
    int w,h,d;
    string label;
};
vector<block> compress(const vector<vector<vector<string>>>&grid,const unordered_map<string,string>&tagTable){
    int Z=grid.size(),Y=grid[0].size(),X=grid[0][0].size();
    vector<vector<vector<bool>>>visited(Z,vector<vector<bool>>(Y,vector<bool>(X,false)));
    vector<block>blocks;
    for(int z=0;z<Z;z++){
        for(int y=0;y<Y;y++){
            for(int x=0;x<X;x++){
                if(visited[z][y][x])continue;
                string label=grid[z][y][x];
                int w=1;
                while(x+w<X){
                    bool same=true;
                    for(int dx=0;dx<w+1;dx++){
                        if(grid[z][y][x+dx]!=label||visited[z][y][x+dx]){same=false;break;}
                    }
                    if(!same)break;
                    w++;
                }
                int h=1;
                while(y+h<Y){
                    bool same=true;
                    for(int dx=0;dx<w;dx++){
                        if(grid[z][y][x+dx]!=label||visited[z][y+h][x+dx]){same=false;break;}
                    }
                    if(!same)break;
                    h++;
                }
                int d=1;
                while(z+d<Z){
                    bool same=true;
                    for(int dy=0;dy<h;dy++){
                        for(int dx=0;dx<w;dx++){
                            if(grid[z+d][y+dy][x+dx]!=label||visited[z+d][y+dy][x+dx]){same=false;break;}
                        }
                        if(!same)break;
                    }
                    if(!same)break;
                    d++;
                }
                for(int dz=0;dz<d;dz++){
                    for(int dy=0;dy<h;dy++){
                        for(int dx=0;dx<w;dx++)visited[z+dz][y+dy][x+dx]=true;
                    }
                }
                block b={x,y,z,w,h,d,tagTable.at(label)};
                blocks.push_back(b);
            }
            
        }
    }
    return blocks;
}
int main(){
    int X=8,Y=8,Z=2;
    unordered_map<string,string>tagTable;
    tagTable["o"]="sea";
    tagTable["w"]="land";
    vector<vector<vector<string>>>grid(Z,vector<vector<string>>(Y,vector<string>(X)));
    for(int y=0;y<Y;y++)for(int x=0;x<X;x++)grid[0][y][x]="o";
    for(int y=0;y<Y;y++){
        for(int x=0;x<X;x++){
            if(x<3)grid[1][y][x]="w";
            else if(x<5)grid[1][y][x]="o";
            else grid[1][y][x]="w";
        }
    }
    vector<block>blocks=compress(grid,tagTable);
    for(auto&b:blocks)cout<<b.x<<","<<b.y<<","<<b.z<<","<<b.w<<","<<b.h<<","<<b.d<<","<<b.label<<"\n";
    return 0;
}