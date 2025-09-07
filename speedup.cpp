#include <chrono>
#include <iostream>
// #include <vector>
// #include <string>
#include <climits>
#include <omp.h>
#include <cstdlib>
#include <unistd.h>
#include <sys/wait.h>

using namespace std;
using namespace chrono;

long long int sum_serial(int n){
    long long int total=0;
    for (int i=1;i<=n;i++){total+=i;}
    return total;
}

long long int sum_parallel(int n){
    long long int total=0;
    #pragma omp paralle for reduction(+:total)
    for (int i=1;i<=n;i++){total+=i;}
    return total;
}

void thread_cnt(){
    #pragma omp parallel
    {
        #pragma omp single
        cout<<omp_get_num_threads()<<endl;
    }  
}
int main(){
    //int argc,char* argv[]
    // thread_cnt();
    // long long int n=atoi(argv[1]);
    // auto start1=high_resolution_clock::now();
    // long long int res1=sum_serial(n);
    // auto elapsed1=duration_cast<milliseconds>(high_resolution_clock::now()-start1);
    // auto start2=high_resolution_clock::now();
    // long long int res2=sum_parallel(n);
    // auto elapsed2=duration_cast<milliseconds>(high_resolution_clock::now()-start2);
    // cout<<"Serial Sum: "<<res1<<", time: "<<elapsed1.count()<<"ms"<<endl;
    // cout<<"Parallel Sum: "<<res2<<", time: "<<elapsed2.count()<<"ms"<<endl;
    // return 0;

    // if (pid<0){
    //     cerr<<"Fork failed"<<endl;
    //     return 1;
    // }
    for (int i = 0; i < 4; i++) {
        pid_t pid = fork();
        if (pid == 0) { // Child
            cout << "Child " << i << " PID: " << getpid() << endl;
            return 0; // Child exits
        }
    }
    // Parent waits for all children
    for (int i = 0; i < 4; i++) {
        wait(NULL);
    }
    cout << "All child processes finished!" << endl;
    return 0;
}